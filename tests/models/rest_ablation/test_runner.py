import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from nfl_quant.models.spread_home_margin_rest_ablation.runner import (
    promotion_gate,
    write_outputs,
)


def metrics_fixture(
    *,
    mae_improvement: float = 0.1,
    rmse_improvement: float = 0.1,
    mae_ci_low: float = 0.01,
    mse_ci_low: float = 0.01,
) -> dict:
    return {
        "aggregate_oof": {
            "mae_improvement": mae_improvement,
            "rmse_improvement": rmse_improvement,
        },
        "bootstrap": {
            "mae": {
                "ci_95": [
                    mae_ci_low,
                    0.2,
                ]
            },
            "mean_squared_error": {
                "ci_95": [
                    mse_ci_low,
                    1.0,
                ]
            },
        },
    }


def test_promotion_gate_requires_all_four_conditions() -> None:
    result = promotion_gate(
        metrics_fixture()
    )

    assert result["automatic_promotion"] is False
    assert result["promotion_eligible"] is True

    assert all(
        result[
            "required_conditions"
        ].values()
    )


def test_promotion_gate_fails_if_one_condition_fails() -> None:
    result = promotion_gate(
        metrics_fixture(
            mae_ci_low=-0.01,
        )
    )

    assert result["promotion_eligible"] is False

    assert (
        result["required_conditions"][
            "mae_ci_lower_bound_positive"
        ]
        is False
    )


def test_zero_improvement_does_not_pass_gate() -> None:
    result = promotion_gate(
        metrics_fixture(
            mae_improvement=0.0,
        )
    )

    assert result["promotion_eligible"] is False


def test_write_outputs_creates_expected_artifacts(
    tmp_path: Path,
) -> None:
    metrics = {
        "aggregate_oof": {
            "games": 1,
        }
    }

    manifest = {
        "experiment_version": (
            "spread_home_margin_rest_context_ablation_v1"
        )
    }

    prediction = {
        "game_id": 1,
        "season": 2019,
        "kickoff_at": datetime(
            2019,
            9,
            8,
            17,
            0,
            tzinfo=UTC,
        ),
        "home_team_id": 10,
        "away_team_id": 20,
        "actual_home_margin": 3.0,
        "control_predicted_home_margin": 2.0,
        "control_error": -1.0,
        "control_absolute_error": 1.0,
        "control_squared_error": 1.0,
        "rest_predicted_home_margin": 2.5,
        "rest_error": -0.5,
        "rest_absolute_error": 0.5,
        "rest_squared_error": 0.25,
        "absolute_error_improvement": 0.5,
        "squared_error_improvement": 0.75,
    }

    write_outputs(
        tmp_path,
        metrics,
        manifest,
        [prediction],
    )

    assert (
        tmp_path
        / "metrics.json"
    ).exists()

    assert (
        tmp_path
        / "manifest.json"
    ).exists()

    predictions_path = (
        tmp_path
        / "walk_forward_predictions.csv"
    )

    assert predictions_path.exists()

    loaded_metrics = json.loads(
        (
            tmp_path
            / "metrics.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    assert loaded_metrics == metrics

    with predictions_path.open(
        newline="",
        encoding="utf-8",
    ) as handle:
        rows = list(
            csv.DictReader(handle)
        )

    assert len(rows) == 1

    assert (
        rows[0]["kickoff_at"]
        == "2019-09-08T17:00:00+00:00"
    )


def test_written_json_disallows_nan(
    tmp_path: Path,
) -> None:
    metrics = {
        "bad": float("nan")
    }

    try:
        write_outputs(
            tmp_path,
            metrics,
            {},
            [],
        )
    except ValueError:
        pass
    else:
        raise AssertionError(
            "JSON outputs must reject NaN"
        )