"""Fresh identical Ridge architectures and paired game-level OOF inference."""

import numpy as np

from nfl_quant.models.spread_home_margin.dataset import target_array
from nfl_quant.models.spread_home_margin.definitions import normalize_training_seasons
from nfl_quant.models.spread_home_margin.evaluation import (
    expanding_season_folds,
    regression_metrics,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_qb_ablation.dataset import (
    paired_arrays,
    prepare_paired_rows,
)
from nfl_quant.models.spread_home_margin_qb_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
)


def paired_metrics(actual, control, qb):
    left, right = regression_metrics(actual, control), regression_metrics(actual, qb)
    return {
        "control": left,
        "treatment": right,
        "mae_improvement": left["mae"] - right["mae"],
        "rmse_improvement": left["rmse"] - right["rmse"],
    }


def aggregate_predictions(rows):
    if len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate paired OOF game")
    return {
        "games": len(rows),
        **paired_metrics(
            [r["actual_home_margin"] for r in rows],
            [r["control_predicted_home_margin"] for r in rows],
            [r["qb_predicted_home_margin"] for r in rows],
        ),
    }


def paired_bootstrap(rows):
    """Resample paired error differences with common game indices in bounded batches."""
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Bootstrap requires unique paired OOF games")
    errors = np.asarray([[r["control_error"], r["qb_error"]] for r in rows], dtype=float)
    if not np.isfinite(errors).all():
        raise ValueError("Bootstrap errors must be finite")
    differences = np.column_stack(
        (np.abs(errors[:, 0]) - np.abs(errors[:, 1]), errors[:, 0] ** 2 - errors[:, 1] ** 2)
    )
    if not np.isfinite(differences).all():
        raise ValueError("Bootstrap squared errors overflowed")
    generator = np.random.default_rng(BOOTSTRAP_SEED)
    samples = np.empty((BOOTSTRAP_RESAMPLES, 2))
    for start in range(0, BOOTSTRAP_RESAMPLES, 250):
        size = min(250, BOOTSTRAP_RESAMPLES - start)
        indices = generator.integers(0, len(rows), size=(size, len(rows)))
        samples[start : start + size] = differences[indices].mean(axis=1)
    return {
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": BOOTSTRAP_SEED,
        "confidence_level": 0.95,
        "method": "paired game-level percentile",
        **{
            name: {
                "mean_improvement": float(differences[:, i].mean()),
                "ci_95": np.percentile(samples[:, i], [2.5, 97.5]).tolist(),
            }
            for i, name in enumerate(("mae", "mean_squared_error"))
        },
    }


def evaluate_walk_forward(rows, reference_rows, seasons):
    seasons = normalize_training_seasons(seasons)
    rows = prepare_paired_rows(rows, reference_rows, seasons)
    for season in seasons:
        if not any(r["season"] == season for r in rows):
            raise ValueError(f"No labeled rows for season {season}")
    folds, predictions = [], []
    for training_seasons, test_season in expanding_season_folds(seasons):
        train = [r for r in rows if r["season"] in training_seasons]
        test = [r for r in rows if r["season"] == test_season]
        if max(r["kickoff_at"] for r in train) >= min(r["kickoff_at"] for r in test):
            raise ValueError("Training/test kickoff ranges overlap")
        x_control, x_qb = paired_arrays(train)
        test_control, test_qb = paired_arrays(test)
        y_train, y_test = target_array(train), target_array(test)
        control, treatment = build_pipeline(), build_pipeline()
        control.fit(x_control, y_train)
        treatment.fit(x_qb, y_train)
        p_control, p_qb = control.predict(test_control), treatment.predict(test_qb)
        if len(p_control) != len(test) or len(p_qb) != len(test):
            raise ValueError("Paired prediction population mismatch")
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                "control_transformed_feature_count": int(control["ridge"].n_features_in_),
                "treatment_transformed_feature_count": int(treatment["ridge"].n_features_in_),
                **paired_metrics(y_test, p_control, p_qb),
            }
        )
        for row, actual, pc, pq in zip(test, y_test, p_control, p_qb, strict=True):
            record = {
                f: row[f]
                for f in ("game_id", "season", "kickoff_at", "home_team_id", "away_team_id")
            }
            record["actual_home_margin"] = float(actual)
            for name, value in (("control", pc), ("qb", pq)):
                error = float(value - actual)
                record.update(
                    {
                        f"{name}_predicted_home_margin": float(value),
                        f"{name}_error": error,
                        f"{name}_absolute_error": abs(error),
                        f"{name}_squared_error": error**2,
                    }
                )
            record.update(
                absolute_error_improvement=record["control_absolute_error"]
                - record["qb_absolute_error"],
                squared_error_improvement=record["control_squared_error"]
                - record["qb_squared_error"],
            )
            predictions.append(record)
    predictions.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    expected_ids = {r["game_id"] for r in rows if r["season"] != seasons[0]}
    if {r["game_id"] for r in predictions} != expected_ids or len(predictions) != len(expected_ids):
        raise ValueError("OOF population differs from expected temporal folds")
    return {
        "folds": folds,
        "aggregate_oof": aggregate_predictions(predictions),
        "bootstrap": paired_bootstrap(predictions),
    }, predictions
