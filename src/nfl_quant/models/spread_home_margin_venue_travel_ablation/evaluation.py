"""Paired expanding-season Ridge evaluation for Venue & Travel Context V1."""

from numbers import Real
from typing import Any

import numpy as np

from nfl_quant.models.spread_home_margin.dataset import (
    prepare_training_rows,
    target_array,
)
from nfl_quant.models.spread_home_margin.definitions import (
    normalize_training_seasons,
)
from nfl_quant.models.spread_home_margin.evaluation import (
    expanding_season_folds,
    regression_metrics,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_venue_travel_ablation.dataset import (
    paired_arrays,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
)


def paired_metrics(
    actual: Any,
    control: Any,
    venue_travel: Any,
) -> dict[str, Any]:
    """Compare paired predictions using CONTROL minus TREATMENT convention."""

    control_metrics = regression_metrics(
        actual,
        control,
    )

    venue_travel_metrics = regression_metrics(
        actual,
        venue_travel,
    )

    return {
        "control": control_metrics,
        "treatment": venue_travel_metrics,
        "mae_improvement": (
            control_metrics["mae"]
            - venue_travel_metrics["mae"]
        ),
        "rmse_improvement": (
            control_metrics["rmse"]
            - venue_travel_metrics["rmse"]
        ),
    }


def aggregate_predictions(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate the exact paired OOF population."""

    if (
        not rows
        or len(
            {
                row["game_id"]
                for row in rows
            }
        )
        != len(rows)
    ):
        raise ValueError(
            "Aggregate requires unique nonempty paired OOF games"
        )

    return {
        "games": len(rows),
        **paired_metrics(
            [
                row["actual_home_margin"]
                for row in rows
            ],
            [
                row["control_predicted_home_margin"]
                for row in rows
            ],
            [
                row["venue_travel_predicted_home_margin"]
                for row in rows
            ],
        ),
    }


def paired_bootstrap(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run the frozen paired game-level percentile bootstrap."""

    if (
        not rows
        or len(
            {
                row["game_id"]
                for row in rows
            }
        )
        != len(rows)
    ):
        raise ValueError(
            "Bootstrap requires unique paired OOF games"
        )

    for row in rows:
        for field in (
            "control_error",
            "venue_travel_error",
        ):
            value = row.get(
                field
            )

            if (
                isinstance(
                    value,
                    (
                        bool,
                        np.bool_,
                    ),
                )
                or not isinstance(
                    value,
                    Real,
                )
            ):
                raise ValueError(
                    "Bootstrap errors must be numeric"
                )

    errors = np.asarray(
        [
            [
                row["control_error"],
                row["venue_travel_error"],
            ]
            for row in rows
        ],
        dtype=float,
    )

    if not np.isfinite(
        errors
    ).all():
        raise ValueError(
            "Bootstrap errors must be finite"
        )

    with np.errstate(
        over="ignore",
        invalid="ignore",
    ):
        differences = np.column_stack(
            (
                np.abs(
                    errors[:, 0]
                )
                - np.abs(
                    errors[:, 1]
                ),
                errors[:, 0] ** 2
                - errors[:, 1] ** 2,
            )
        )

    if not np.isfinite(
        differences
    ).all():
        raise ValueError(
            "Bootstrap squared errors overflowed"
        )

    generator = np.random.default_rng(
        BOOTSTRAP_SEED
    )

    samples = np.empty(
        (
            BOOTSTRAP_RESAMPLES,
            2,
        )
    )

    for start in range(
        0,
        BOOTSTRAP_RESAMPLES,
        250,
    ):
        batch_size = min(
            250,
            BOOTSTRAP_RESAMPLES - start,
        )

        indices = generator.integers(
            0,
            len(rows),
            size=(
                batch_size,
                len(rows),
            ),
        )

        samples[
            start : start + batch_size
        ] = differences[
            indices
        ].mean(
            axis=1
        )

    return {
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": BOOTSTRAP_SEED,
        "confidence_level": 0.95,
        "method": "paired game-level percentile",
        "mae": {
            "mean_improvement": float(
                differences[
                    :,
                    0,
                ].mean()
            ),
            "ci_95": np.percentile(
                samples[
                    :,
                    0,
                ],
                [
                    2.5,
                    97.5,
                ],
            ).tolist(),
        },
        "mean_squared_error": {
            "mean_improvement": float(
                differences[
                    :,
                    1,
                ].mean()
            ),
            "ci_95": np.percentile(
                samples[
                    :,
                    1,
                ],
                [
                    2.5,
                    97.5,
                ],
            ).tolist(),
        },
    }


def evaluate_walk_forward(
    rows: list[dict[str, Any]],
    seasons: tuple[int, ...],
) -> tuple[
    dict[str, Any],
    list[dict[str, Any]],
]:
    """Evaluate CONTROL and Venue/Travel treatment on identical temporal folds."""

    normalized_seasons = normalize_training_seasons(
        seasons
    )

    prepared = prepare_training_rows(
        rows,
        normalized_seasons,
    )

    if len(
        prepared
    ) != len(
        rows
    ):
        raise ValueError(
            "Evaluation requires already joined paired rows"
        )

    rows = list(
        prepared
    )

    paired_arrays(
        rows
    )

    for season in normalized_seasons:
        if not any(
            row["season"]
            == season
            for row in rows
        ):
            raise ValueError(
                f"No joined games for requested season {season}"
            )

    folds: list[
        dict[str, Any]
    ] = []

    predictions: list[
        dict[str, Any]
    ] = []

    for (
        training_seasons,
        test_season,
    ) in expanding_season_folds(
        normalized_seasons
    ):
        train = [
            row
            for row in rows
            if row["season"]
            in training_seasons
        ]

        test = [
            row
            for row in rows
            if row["season"]
            == test_season
        ]

        if (
            max(
                row["kickoff_at"]
                for row in train
            )
            >= min(
                row["kickoff_at"]
                for row in test
            )
        ):
            raise ValueError(
                "Training/test kickoff ranges overlap"
            )

        (
            x_control,
            x_venue_travel,
        ) = paired_arrays(
            train
        )

        (
            test_control,
            test_venue_travel,
        ) = paired_arrays(
            test
        )

        y_train = target_array(
            train
        )

        y_test = target_array(
            test
        )

        control_model = build_pipeline()
        venue_travel_model = build_pipeline()

        control_model.fit(
            x_control,
            y_train,
        )

        venue_travel_model.fit(
            x_venue_travel,
            y_train,
        )

        control_predictions = (
            control_model.predict(
                test_control
            )
        )

        venue_travel_predictions = (
            venue_travel_model.predict(
                test_venue_travel
            )
        )

        if (
            len(
                control_predictions
            )
            != len(
                test
            )
            or len(
                venue_travel_predictions
            )
            != len(
                test
            )
        ):
            raise ValueError(
                "Paired prediction population mismatch"
            )

        fold_metrics = paired_metrics(
            y_test,
            control_predictions,
            venue_travel_predictions,
        )

        folds.append(
            {
                "training_seasons": list(
                    training_seasons
                ),
                "test_season": test_season,
                "n_train": len(
                    train
                ),
                "n_test": len(
                    test
                ),
                "control_raw_feature_count": (
                    x_control.shape[
                        1
                    ]
                ),
                "treatment_raw_feature_count": (
                    x_venue_travel.shape[
                        1
                    ]
                ),
                "control_transformed_feature_count": int(
                    control_model[
                        "ridge"
                    ].n_features_in_
                ),
                "treatment_transformed_feature_count": int(
                    venue_travel_model[
                        "ridge"
                    ].n_features_in_
                ),
                **fold_metrics,
            }
        )

        for (
            row,
            actual,
            control_prediction,
            venue_travel_prediction,
        ) in zip(
            test,
            y_test,
            control_predictions,
            venue_travel_predictions,
            strict=True,
        ):
            record = {
                field: row[
                    field
                ]
                for field in (
                    "game_id",
                    "season",
                    "kickoff_at",
                    "home_team_id",
                    "away_team_id",
                )
            }

            record[
                "actual_home_margin"
            ] = float(
                actual
            )

            for (
                name,
                prediction,
            ) in (
                (
                    "control",
                    control_prediction,
                ),
                (
                    "venue_travel",
                    venue_travel_prediction,
                ),
            ):
                error = float(
                    prediction
                    - actual
                )

                record.update(
                    {
                        f"{name}_predicted_home_margin": float(
                            prediction
                        ),
                        f"{name}_error": error,
                        f"{name}_absolute_error": abs(
                            error
                        ),
                        f"{name}_squared_error": (
                            error**2
                        ),
                    }
                )

            record.update(
                {
                    "absolute_error_improvement": (
                        record[
                            "control_absolute_error"
                        ]
                        - record[
                            "venue_travel_absolute_error"
                        ]
                    ),
                    "squared_error_improvement": (
                        record[
                            "control_squared_error"
                        ]
                        - record[
                            "venue_travel_squared_error"
                        ]
                    ),
                }
            )

            predictions.append(
                record
            )

    predictions.sort(
        key=lambda row: (
            row[
                "kickoff_at"
            ],
            row[
                "game_id"
            ],
        )
    )

    expected_oof_games = {
        row["game_id"]
        for row in rows
        if row["season"]
        != normalized_seasons[
            0
        ]
    }

    actual_oof_games = {
        row["game_id"]
        for row in predictions
    }

    if (
        actual_oof_games
        != expected_oof_games
        or len(
            predictions
        )
        != len(
            expected_oof_games
        )
    ):
        raise ValueError(
            "OOF population differs from expected temporal folds"
        )

    return (
        {
            "folds": folds,
            "aggregate_oof": (
                aggregate_predictions(
                    predictions
                )
            ),
            "bootstrap": (
                paired_bootstrap(
                    predictions
                )
            ),
            "season_direction": {
                "test_seasons": len(
                    folds
                ),
                "mae_treatment_better": sum(
                    fold[
                        "mae_improvement"
                    ]
                    > 0
                    for fold in folds
                ),
                "rmse_treatment_better": sum(
                    fold[
                        "rmse_improvement"
                    ]
                    > 0
                    for fold in folds
                ),
            },
        },
        predictions,
    )