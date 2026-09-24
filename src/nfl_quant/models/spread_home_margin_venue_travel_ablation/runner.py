"""Run the frozen Venue & Travel ablation without database writes or model artifacts."""

import csv
import json
import platform
from datetime import UTC
from importlib.metadata import version
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
)
from nfl_quant.models.spread_home_margin.dataset import (
    load_training_rows,
)
from nfl_quant.models.spread_home_margin.definitions import (
    RIDGE_ALPHA,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.dataset import (
    experiment_fingerprint,
    load_game_venue_rows,
    load_team_travel_rows,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    CONTROL_COLUMNS,
    DEFAULT_OUTPUT_DIR,
    EXPERIMENT_VERSION,
    GAME_VENUE_COLUMNS,
    PREDICTION_COLUMNS,
    PRIMARY_COHORT,
    TEAM_TRAVEL_COLUMNS,
    TREATMENT_COLUMNS,
    VENUE_TRAVEL_COLUMNS,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.evaluation import (
    evaluate_walk_forward,
)


def promotion_gate(
    metrics: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate the pre-registered Venue & Travel promotion gate."""

    aggregate = metrics[
        "aggregate_oof"
    ]

    bootstrap = metrics[
        "bootstrap"
    ]

    conditions = {
        "aggregate_mae_improvement_positive": (
            aggregate[
                "mae_improvement"
            ]
            > 0
        ),
        "aggregate_rmse_improvement_positive": (
            aggregate[
                "rmse_improvement"
            ]
            > 0
        ),
        "mae_ci_lower_bound_positive": (
            bootstrap[
                "mae"
            ][
                "ci_95"
            ][
                0
            ]
            > 0
        ),
        "mse_ci_lower_bound_positive": (
            bootstrap[
                "mean_squared_error"
            ][
                "ci_95"
            ][
                0
            ]
            > 0
        ),
    }

    return {
        "automatic_promotion": False,
        "required_conditions": conditions,
        "promotion_eligible": all(
            conditions.values()
        ),
        "interpretation": (
            "Promotion eligibility applies only to this frozen "
            "Venue & Travel Context V1 treatment under the "
            "frozen Ridge setup."
        ),
    }


def write_outputs(
    directory: Path,
    metrics: dict[str, Any],
    manifest: dict[str, Any],
    predictions: list[dict[str, Any]],
) -> None:
    """Write deterministic experiment artifacts."""

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    for name, data in (
        (
            "metrics",
            metrics,
        ),
        (
            "manifest",
            manifest,
        ),
    ):
        (
            directory
            / f"{name}.json"
        ).write_text(
            json.dumps(
                data,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
        )

    predictions_path = (
        directory
        / "walk_forward_predictions.csv"
    )

    with predictions_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=PREDICTION_COLUMNS,
        )

        writer.writeheader()

        for row in predictions:
            data = dict(
                row
            )

            data[
                "kickoff_at"
            ] = (
                data[
                    "kickoff_at"
                ]
                .astimezone(
                    UTC
                )
                .isoformat()
            )

            writer.writerow(
                data
            )


def build_manifest(
    *,
    summary: dict[str, Any],
    predictions: list[dict[str, Any]],
    joined_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the frozen Venue & Travel experiment manifest."""

    return {
        "experiment_version": EXPERIMENT_VERSION,
        "cohort_name": PRIMARY_COHORT.name,
        "cohort_temporal_standard": (
            PRIMARY_COHORT.temporal_standard
        ),
        "matrix_version": GAME_MODEL_MATRIX_VERSION,
        "game_venue_feature_version": (
            GAME_VENUE_VERSION
        ),
        "team_travel_feature_version": (
            TEAM_TRAVEL_VERSION
        ),
        "control_raw_feature_count": len(
            CONTROL_COLUMNS
        ),
        "game_venue_feature_count": len(
            GAME_VENUE_COLUMNS
        ),
        "team_travel_feature_count": len(
            TEAM_TRAVEL_COLUMNS
        ),
        "venue_travel_feature_count": len(
            VENUE_TRAVEL_COLUMNS
        ),
        "treatment_raw_feature_count": len(
            TREATMENT_COLUMNS
        ),
        "control_feature_columns": list(
            CONTROL_COLUMNS
        ),
        "game_venue_feature_columns": list(
            GAME_VENUE_COLUMNS
        ),
        "team_travel_feature_columns": list(
            TEAM_TRAVEL_COLUMNS
        ),
        "venue_travel_feature_columns": list(
            VENUE_TRAVEL_COLUMNS
        ),
        "treatment_feature_columns": list(
            TREATMENT_COLUMNS
        ),
        "ridge_alpha": RIDGE_ALPHA,
        "solver": "svd",
        "preprocessing": {
            "imputer": {
                "strategy": "median",
                "add_indicator": True,
                "keep_empty_features": True,
            },
            "scaler": "StandardScaler",
            "fit_scope": "training fold only",
        },
        "requested_seasons": list(
            PRIMARY_COHORT.seasons
        ),
        "oof_test_seasons": list(
            PRIMARY_COHORT.seasons[
                1:
            ]
        ),
        "oof_game_count": len(
            predictions
        ),
        **summary,
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "experiment_data_fingerprint": (
            experiment_fingerprint(
                joined_rows
            )
        ),
        "venue_travel_missingness_policy": {
            "exclude_missing_context": False,
            "impute_context": False,
            "require_complete_context": True,
            "require_finite_treatment_values": True,
            "behavior": (
                "fail before evaluation if any frozen "
                "Venue & Travel treatment value is missing "
                "or non-finite"
            ),
        },
        "venue_resolution_policy": {
            "resolution": (
                "canonical Venue & Travel Context V1"
            ),
            "game_venue_corrections": (
                "included"
            ),
            "historical_source_revision_reconstruction": (
                False
            ),
        },
        "python_version": platform.python_version(),
        "library_versions": {
            name: version(
                name
            )
            for name in (
                "numpy",
                "scikit-learn",
                "scipy",
                "joblib",
            )
        },
        "promotion_policy": {
            "automatic_promotion": False,
            "required_conditions": [
                "aggregate MAE improvement > 0",
                "aggregate RMSE improvement > 0",
                (
                    "paired MAE-improvement 95% CI "
                    "lower bound > 0"
                ),
                (
                    "paired MSE-improvement 95% CI "
                    "lower bound > 0"
                ),
            ],
        },
    }


def run_from_rows(
    matrix_rows: list[dict[str, Any]],
    game_venue_rows: list[dict[str, Any]],
    team_travel_rows: list[dict[str, Any]],
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    """Run the pre-registered experiment from already loaded rows."""

    joined_rows, summary = prepare_cohort(
        matrix_rows,
        game_venue_rows,
        team_travel_rows,
        PRIMARY_COHORT,
    )

    metrics, predictions = (
        evaluate_walk_forward(
            joined_rows,
            PRIMARY_COHORT.seasons,
        )
    )

    metrics.update(
        {
            "experiment_version": (
                EXPERIMENT_VERSION
            ),
            "cohort_name": (
                PRIMARY_COHORT.name
            ),
            "cohort_temporal_standard": (
                PRIMARY_COHORT.temporal_standard
            ),
            "improvement_convention": (
                "positive = CONTROL error - TREATMENT error"
            ),
        }
    )

    metrics[
        "promotion_gate"
    ] = promotion_gate(
        metrics
    )

    manifest = build_manifest(
        summary=summary,
        predictions=predictions,
        joined_rows=joined_rows,
    )

    result_directory = (
        Path(
            output_dir
        )
        / PRIMARY_COHORT.name
    )

    write_outputs(
        result_directory,
        metrics,
        manifest,
        predictions,
    )

    return {
        "metrics": metrics,
        "manifest": manifest,
    }


def run_ablation(
    engine: Engine,
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    """Load one read-only snapshot and run Venue & Travel Ablation V1."""

    seasons = (
        PRIMARY_COHORT.seasons
    )

    with engine.connect() as connection:
        connection = (
            connection.execution_options(
                isolation_level=(
                    "REPEATABLE READ"
                )
            )
        )

        with connection.begin():
            connection.execute(
                text(
                    "SET TRANSACTION READ ONLY"
                )
            )

            matrix_rows = (
                load_training_rows(
                    connection,
                    seasons,
                )
            )

            game_venue_rows = (
                load_game_venue_rows(
                    connection,
                    seasons,
                )
            )

            team_travel_rows = (
                load_team_travel_rows(
                    connection,
                    seasons,
                )
            )

    return run_from_rows(
        matrix_rows,
        game_venue_rows,
        team_travel_rows,
        output_dir=output_dir,
    )