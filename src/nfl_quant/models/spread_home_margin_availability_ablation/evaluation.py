"""Paired expanding-season Ridge evaluation and common-index bootstrap."""

from numbers import Real

import numpy as np

from nfl_quant.models.spread_home_margin.dataset import prepare_training_rows, target_array
from nfl_quant.models.spread_home_margin.definitions import normalize_training_seasons
from nfl_quant.models.spread_home_margin.evaluation import (
    expanding_season_folds,
    regression_metrics,
)
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_availability_ablation.dataset import paired_arrays
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
)


def paired_metrics(actual, control, availability):
    left, right = regression_metrics(actual, control), regression_metrics(actual, availability)
    return {
        "control": left,
        "treatment": right,
        "mae_improvement": left["mae"] - right["mae"],
        "rmse_improvement": left["rmse"] - right["rmse"],
    }


def aggregate_predictions(rows):
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Aggregate requires unique nonempty paired OOF games")
    return {
        "games": len(rows),
        **paired_metrics(
            [r["actual_home_margin"] for r in rows],
            [r["control_predicted_home_margin"] for r in rows],
            [r["availability_predicted_home_margin"] for r in rows],
        ),
    }


def paired_bootstrap(rows):
    """Frozen QB-ablation convention: paired percentile resamples, never separate arms."""
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Bootstrap requires unique paired OOF games")
    for r in rows:
        for field in ("control_error", "availability_error"):
            value = r.get(field)
            if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
                raise ValueError("Bootstrap errors must be numeric")
    errors = np.asarray([[r["control_error"], r["availability_error"]] for r in rows], dtype=float)
    if not np.isfinite(errors).all():
        raise ValueError("Bootstrap errors must be finite")
    with np.errstate(over="ignore", invalid="ignore"):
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


def evaluate_walk_forward(rows, seasons):
    seasons = normalize_training_seasons(seasons)
    prepared = prepare_training_rows(rows, seasons)
    if len(prepared) != len(rows):
        raise ValueError("Evaluation requires already eligible paired rows")
    rows = prepared
    paired_arrays(rows)
    for season in seasons:
        if not any(r["season"] == season for r in rows):
            raise ValueError(f"No eligible games for requested season {season}")
    folds, predictions = [], []
    for training_seasons, test_season in expanding_season_folds(seasons):
        train = [r for r in rows if r["season"] in training_seasons]
        test = [r for r in rows if r["season"] == test_season]
        if max(r["kickoff_at"] for r in train) >= min(r["kickoff_at"] for r in test):
            raise ValueError("Training/test kickoff ranges overlap")
        x_control, x_availability = paired_arrays(train)
        test_control, test_availability = paired_arrays(test)
        y_train, y_test = target_array(train), target_array(test)
        control, treatment = build_pipeline(), build_pipeline()
        control.fit(x_control, y_train)
        treatment.fit(x_availability, y_train)
        pc, pa = control.predict(test_control), treatment.predict(test_availability)
        if len(pc) != len(test) or len(pa) != len(test):
            raise ValueError("Paired prediction population mismatch")
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                "control_raw_feature_count": x_control.shape[1],
                "treatment_raw_feature_count": x_availability.shape[1],
                "control_transformed_feature_count": int(control["ridge"].n_features_in_),
                "treatment_transformed_feature_count": int(treatment["ridge"].n_features_in_),
                **paired_metrics(y_test, pc, pa),
            }
        )
        for row, actual, left, right in zip(test, y_test, pc, pa, strict=True):
            record = {
                f: row[f]
                for f in ("game_id", "season", "kickoff_at", "home_team_id", "away_team_id")
            }
            record["actual_home_margin"] = float(actual)
            for name, value in (("control", left), ("availability", right)):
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
                - record["availability_absolute_error"],
                squared_error_improvement=record["control_squared_error"]
                - record["availability_squared_error"],
            )
            predictions.append(record)
    predictions.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    expected = {r["game_id"] for r in rows if r["season"] != seasons[0]}
    if {r["game_id"] for r in predictions} != expected or len(predictions) != len(expected):
        raise ValueError("OOF population differs from expected temporal folds")
    return {
        "folds": folds,
        "aggregate_oof": aggregate_predictions(predictions),
        "bootstrap": paired_bootstrap(predictions),
        "season_direction": {
            "test_seasons": len(folds),
            "mae_treatment_better": sum(f["mae_improvement"] > 0 for f in folds),
            "rmse_treatment_better": sum(f["rmse_improvement"] > 0 for f in folds),
        },
    }, predictions
