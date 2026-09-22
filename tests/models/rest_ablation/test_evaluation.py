from datetime import UTC, datetime

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin_rest_ablation.evaluation import (
    aggregate_predictions,
    evaluate_walk_forward,
    paired_bootstrap,
    paired_metrics,
)


def joined_row(
    *,
    game_id: int,
    season: int,
    month: int,
    day: int,
    target: float,
    rest_hours: float | None = 168.0,
) -> dict:
    row = {
        column: 0.0
        for column in MODEL_FEATURE_COLUMNS
    }

    if rest_hours is None:
        short = None
        extended = None
    else:
        short = rest_hours < 156.0
        extended = rest_hours > 180.0

    row.update(
        {
            "game_id": game_id,
            "season": season,
            "season_phase": "regular",
            "week": 1,
            "kickoff_at": datetime(
                season,
                month,
                day,
                17,
                0,
                tzinfo=UTC,
            ),
            "home_team_id": 10,
            "away_team_id": 20,
            "source_fingerprint": f"matrix-{game_id}",
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "game_status": "final",
            "target_home_margin": target,
            "home_rest_hours_since_previous_kickoff": rest_hours,
            "home_short_rest_flag": short,
            "home_extended_rest_flag": extended,
            "home_games_in_prior_14_days": (
                0 if rest_hours is None else 1
            ),
            "home_games_in_prior_21_days": (
                0 if rest_hours is None else 2
            ),
            "away_rest_hours_since_previous_kickoff": rest_hours,
            "away_short_rest_flag": short,
            "away_extended_rest_flag": extended,
            "away_games_in_prior_14_days": (
                0 if rest_hours is None else 1
            ),
            "away_games_in_prior_21_days": (
                0 if rest_hours is None else 2
            ),
        }
    )

    return row


def prediction_row(
    *,
    game_id: int,
    actual: float,
    control: float,
    rest: float,
) -> dict:
    control_error = control - actual
    rest_error = rest - actual

    return {
        "game_id": game_id,
        "actual_home_margin": actual,
        "control_predicted_home_margin": control,
        "rest_predicted_home_margin": rest,
        "control_error": control_error,
        "rest_error": rest_error,
    }


def test_paired_metrics_positive_means_rest_is_better() -> None:
    metrics = paired_metrics(
        np.asarray([0.0, 0.0]),
        np.asarray([2.0, -2.0]),
        np.asarray([1.0, -1.0]),
    )

    assert metrics["control"]["mae"] == 2.0
    assert metrics["treatment"]["mae"] == 1.0
    assert metrics["mae_improvement"] == 1.0
    assert metrics["rmse_improvement"] == 1.0


def test_aggregate_requires_unique_games() -> None:
    rows = [
        {
            **prediction_row(
                game_id=1,
                actual=0.0,
                control=1.0,
                rest=0.5,
            ),
            "game_id": 1,
        },
        {
            **prediction_row(
                game_id=1,
                actual=0.0,
                control=1.0,
                rest=0.5,
            ),
            "game_id": 1,
        },
    ]

    with pytest.raises(
        ValueError,
        match="unique nonempty paired OOF games",
    ):
        aggregate_predictions(rows)


def test_bootstrap_uses_paired_improvement_convention() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=2.0,
            rest=1.0,
        ),
        prediction_row(
            game_id=2,
            actual=0.0,
            control=-3.0,
            rest=-1.0,
        ),
    ]

    result = paired_bootstrap(rows)

    assert result["resamples"] == 20_000
    assert result["seed"] == 42
    assert (
        result["mae"]["mean_improvement"]
        > 0
    )
    assert (
        result[
            "mean_squared_error"
        ]["mean_improvement"]
        > 0
    )


def test_bootstrap_is_reproducible() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=2.0,
            rest=1.0,
        ),
        prediction_row(
            game_id=2,
            actual=1.0,
            control=-1.0,
            rest=0.5,
        ),
        prediction_row(
            game_id=3,
            actual=-2.0,
            control=1.0,
            rest=-1.5,
        ),
    ]

    assert paired_bootstrap(
        rows
    ) == paired_bootstrap(
        rows
    )


def test_bootstrap_rejects_nonfinite_errors() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=1.0,
            rest=0.5,
        )
    ]

    rows[0]["rest_error"] = np.inf

    with pytest.raises(
        ValueError,
        match="finite",
    ):
        paired_bootstrap(rows)


def test_walk_forward_uses_exact_paired_oof_population() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=3.0,
            rest_hours=None,
        ),
        joined_row(
            game_id=2,
            season=2018,
            month=9,
            day=16,
            target=-1.0,
        ),
        joined_row(
            game_id=3,
            season=2019,
            month=9,
            day=8,
            target=7.0,
            rest_hours=None,
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-4.0,
        ),
        joined_row(
            game_id=5,
            season=2020,
            month=9,
            day=13,
            target=2.0,
            rest_hours=None,
        ),
        joined_row(
            game_id=6,
            season=2020,
            month=9,
            day=20,
            target=-6.0,
        ),
    ]

    metrics, predictions = evaluate_walk_forward(
        rows,
        (
            2018,
            2019,
            2020,
        ),
    )

    assert {
        row["game_id"]
        for row in predictions
    } == {
        3,
        4,
        5,
        6,
    }

    assert len(predictions) == 4
    assert len(metrics["folds"]) == 2

    assert (
        metrics["aggregate_oof"]["games"]
        == 4
    )

    for fold in metrics["folds"]:
        assert (
            fold[
                "control_raw_feature_count"
            ]
            == 120
        )
        assert (
            fold[
                "treatment_raw_feature_count"
            ]
            == 130
        )


def test_walk_forward_preserves_cold_start_missingness() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=1.0,
            rest_hours=None,
        ),
        joined_row(
            game_id=2,
            season=2018,
            month=9,
            day=16,
            target=-1.0,
        ),
        joined_row(
            game_id=3,
            season=2019,
            month=9,
            day=8,
            target=2.0,
            rest_hours=None,
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-2.0,
        ),
    ]

    metrics, predictions = evaluate_walk_forward(
        rows,
        (
            2018,
            2019,
        ),
    )

    assert len(predictions) == 2

    fold = metrics["folds"][0]

    assert (
        fold[
            "treatment_transformed_feature_count"
        ]
        >= fold[
            "treatment_raw_feature_count"
        ]
    )