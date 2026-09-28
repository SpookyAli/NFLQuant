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
from nfl_quant.models.spread_home_margin_elo_context_ablation.dataset import (
    paired_arrays,
)
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import (
    BOOTSTRAP_CONFIDENCE_LEVEL,
    BOOTSTRAP_METHOD,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    PREDICTION_COLUMNS,
)


def _numeric_vector(values):
    try:
        values = list(values)
    except TypeError as exc:
        raise ValueError("Predictions/errors must be vectors") from exc
    if any(isinstance(v, (bool, np.bool_)) or not isinstance(v, Real) for v in values):
        raise ValueError("Predictions/errors must be numeric")
    try:
        result = np.asarray(values, dtype=float)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("Invalid prediction/error values") from exc
    if result.ndim != 1 or not np.isfinite(result).all():
        raise ValueError("Predictions/errors must be finite vectors")
    return result


def paired_metrics(actual, control, treatment):
    actual, control, treatment = map(_numeric_vector, (actual, control, treatment))
    with np.errstate(over="ignore", invalid="ignore"):
        left, right = regression_metrics(actual, control), regression_metrics(actual, treatment)
    if not all(np.isfinite(v) for metrics in (left, right) for v in metrics.values()):
        raise ValueError("Prediction errors overflowed")
    return {
        "control": left,
        "treatment": right,
        "mae_improvement": left["mae"] - right["mae"],
        "rmse_improvement": left["rmse"] - right["rmse"],
    }


def aggregate_predictions(rows):
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Aggregate requires unique nonempty paired OOF games")
    for field in (
        "control_error",
        "treatment_error",
        "control_absolute_error",
        "treatment_absolute_error",
        "control_squared_error",
        "treatment_squared_error",
        "absolute_error_improvement",
        "squared_error_improvement",
    ):
        _numeric_vector([r[field] for r in rows if field in r])
    return {
        "games": len(rows),
        **paired_metrics(
            [r["actual_home_margin"] for r in rows],
            [r["control_predicted_home_margin"] for r in rows],
            [r["treatment_predicted_home_margin"] for r in rows],
        ),
    }


def paired_bootstrap(rows):
    """Frozen Elo-ablation convention: paired percentile resamples, never separate arms."""
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("Bootstrap requires unique paired OOF games")
    for r in rows:
        for field in ("control_error", "treatment_error"):
            value = r.get(field)
            if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
                raise ValueError("Bootstrap errors must be numeric")
    errors = np.column_stack(
        (
            _numeric_vector([r["control_error"] for r in rows]),
            _numeric_vector([r["treatment_error"] for r in rows]),
        )
    )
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
        with np.errstate(over="ignore", invalid="ignore"):
            samples[start : start + size] = differences[indices].mean(axis=1)
    if not np.isfinite(samples).all():
        raise ValueError("Bootstrap means overflowed")
    with np.errstate(over="ignore", invalid="ignore"):
        observed = np.array([differences[:, i].mean() for i in range(2)])
        bootstrap_mean = np.array([samples[:, i].mean() for i in range(2)])
        intervals = np.percentile(samples, [2.5, 97.5], axis=0)
    if not all(np.isfinite(v).all() for v in (observed, bootstrap_mean, intervals)):
        raise ValueError("Bootstrap summary overflowed")
    return {
        "resamples": BOOTSTRAP_RESAMPLES,
        "seed": BOOTSTRAP_SEED,
        "confidence_level": BOOTSTRAP_CONFIDENCE_LEVEL,
        "method": BOOTSTRAP_METHOD,
        **{
            name: {
                "observed_mean_improvement": float(observed[i]),
                "bootstrap_mean_improvement": float(bootstrap_mean[i]),
                "ci_95": intervals[:, i].tolist(),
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
        x_control, x_treatment = paired_arrays(train)
        test_control, test_treatment = paired_arrays(test)
        y_train, y_test = target_array(train), target_array(test)
        control, treatment = build_pipeline(), build_pipeline()
        control.fit(x_control, y_train)
        treatment.fit(x_treatment, y_train)
        pc, pa = control.predict(test_control), treatment.predict(test_treatment)
        if len(pc) != len(test) or len(pa) != len(test):
            raise ValueError("Paired prediction population mismatch")
        folds.append(
            {
                "training_seasons": list(training_seasons),
                "test_season": test_season,
                "n_train": len(train),
                "n_test": len(test),
                "control_raw_feature_count": x_control.shape[1],
                "treatment_raw_feature_count": x_treatment.shape[1],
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
            for name, value in (("control", left), ("treatment", right)):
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
                - record["treatment_absolute_error"],
                squared_error_improvement=record["control_squared_error"]
                - record["treatment_squared_error"],
            )
            predictions.append({field: record[field] for field in PREDICTION_COLUMNS})
    predictions.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    expected = {r["game_id"] for r in rows if r["season"] != seasons[0]}
    if {r["game_id"] for r in predictions} != expected or len(predictions) != len(expected):
        raise ValueError("OOF population differs from expected temporal folds")
    expected_seasons = {r["game_id"]: r["season"] for r in rows}
    if any(r["season"] != expected_seasons[r["game_id"]] for r in predictions):
        raise ValueError("Incorrect OOF season assignment")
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


def promotion_assessment(metrics):
    """Four strictly positive conditions permit later consideration only."""
    values = (
        ("aggregate_mae_improvement_positive", metrics["aggregate_oof"]["mae_improvement"]),
        ("aggregate_rmse_improvement_positive", metrics["aggregate_oof"]["rmse_improvement"]),
        ("mae_ci_lower_bound_positive", metrics["bootstrap"]["mae"]["ci_95"][0]),
        ("mse_ci_lower_bound_positive", metrics["bootstrap"]["mean_squared_error"]["ci_95"][0]),
    )
    _numeric_vector([value for _, value in values])
    conditions = [
        dict(name=name, value=float(value), passed=bool(value > 0)) for name, value in values
    ]
    return {
        "eligible": all(condition["passed"] for condition in conditions),
        "conditions": conditions,
        "automatic_promotion": False,
        "interpretation": "Eligibility means later consideration only; no automatic promotion",
    }
