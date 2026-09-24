from datetime import UTC, datetime

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.evaluation import (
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
    elevation_m: float = 100.0,
    international: bool = False,
    home_distance_km: float = 0.0,
    home_timezone_shift: float = 0.0,
    away_distance_km: float = 500.0,
    away_timezone_shift: float = 1.0,
) -> dict:
    row = {
        column: 0.0
        for column in MODEL_FEATURE_COLUMNS
    }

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
            "venue_elevation_m": elevation_m,
            "international_venue_flag": international,
            "home_distance_from_home_anchor_km": (
                home_distance_km
            ),
            "home_timezone_shift_from_home_anchor_hours": (
                home_timezone_shift
            ),
            (
                "home_absolute_timezone_shift_from_home_anchor_hours"
            ): abs(
                home_timezone_shift
            ),
            "away_distance_from_home_anchor_km": (
                away_distance_km
            ),
            "away_timezone_shift_from_home_anchor_hours": (
                away_timezone_shift
            ),
            (
                "away_absolute_timezone_shift_from_home_anchor_hours"
            ): abs(
                away_timezone_shift
            ),
        }
    )

    return row


def prediction_row(
    *,
    game_id: int,
    actual: float,
    control: float,
    venue_travel: float,
) -> dict:
    control_error = (
        control
        - actual
    )

    venue_travel_error = (
        venue_travel
        - actual
    )

    return {
        "game_id": game_id,
        "actual_home_margin": actual,
        "control_predicted_home_margin": control,
        "venue_travel_predicted_home_margin": (
            venue_travel
        ),
        "control_error": control_error,
        "venue_travel_error": venue_travel_error,
    }


def test_paired_metrics_positive_means_treatment_is_better() -> None:
    metrics = paired_metrics(
        np.asarray(
            [
                0.0,
                0.0,
            ]
        ),
        np.asarray(
            [
                2.0,
                -2.0,
            ]
        ),
        np.asarray(
            [
                1.0,
                -1.0,
            ]
        ),
    )

    assert (
        metrics["control"]["mae"]
        == 2.0
    )

    assert (
        metrics["treatment"]["mae"]
        == 1.0
    )

    assert (
        metrics["mae_improvement"]
        == 1.0
    )

    assert (
        metrics["rmse_improvement"]
        == 1.0
    )


def test_paired_metrics_negative_means_treatment_is_worse() -> None:
    metrics = paired_metrics(
        np.asarray(
            [
                0.0,
                0.0,
            ]
        ),
        np.asarray(
            [
                1.0,
                -1.0,
            ]
        ),
        np.asarray(
            [
                2.0,
                -2.0,
            ]
        ),
    )

    assert (
        metrics["mae_improvement"]
        == -1.0
    )

    assert (
        metrics["rmse_improvement"]
        == -1.0
    )


def test_aggregate_requires_unique_games() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=1.0,
            venue_travel=0.5,
        ),
        prediction_row(
            game_id=1,
            actual=0.0,
            control=1.0,
            venue_travel=0.5,
        ),
    ]

    with pytest.raises(
        ValueError,
        match=(
            "unique nonempty "
            "paired OOF games"
        ),
    ):
        aggregate_predictions(
            rows
        )


def test_aggregate_rejects_empty_population() -> None:
    with pytest.raises(
        ValueError,
        match=(
            "unique nonempty "
            "paired OOF games"
        ),
    ):
        aggregate_predictions(
            []
        )


def test_bootstrap_uses_paired_improvement_convention() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=2.0,
            venue_travel=1.0,
        ),
        prediction_row(
            game_id=2,
            actual=0.0,
            control=-3.0,
            venue_travel=-1.0,
        ),
    ]

    result = paired_bootstrap(
        rows
    )

    assert (
        result["resamples"]
        == 20_000
    )

    assert (
        result["seed"]
        == 42
    )

    assert (
        result[
            "confidence_level"
        ]
        == 0.95
    )

    assert (
        result["method"]
        == "paired game-level percentile"
    )

    assert (
        result[
            "mae"
        ][
            "mean_improvement"
        ]
        > 0
    )

    assert (
        result[
            "mean_squared_error"
        ][
            "mean_improvement"
        ]
        > 0
    )


def test_bootstrap_is_reproducible() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=2.0,
            venue_travel=1.0,
        ),
        prediction_row(
            game_id=2,
            actual=1.0,
            control=-1.0,
            venue_travel=0.5,
        ),
        prediction_row(
            game_id=3,
            actual=-2.0,
            control=1.0,
            venue_travel=-1.5,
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
            venue_travel=0.5,
        )
    ]

    rows[
        0
    ][
        "venue_travel_error"
    ] = np.inf

    with pytest.raises(
        ValueError,
        match="finite",
    ):
        paired_bootstrap(
            rows
        )


def test_bootstrap_rejects_nonnumeric_errors() -> None:
    rows = [
        prediction_row(
            game_id=1,
            actual=0.0,
            control=1.0,
            venue_travel=0.5,
        )
    ]

    rows[
        0
    ][
        "control_error"
    ] = "bad"

    with pytest.raises(
        ValueError,
        match="numeric",
    ):
        paired_bootstrap(
            rows
        )


def test_walk_forward_uses_exact_paired_oof_population() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=3.0,
            away_distance_km=100.0,
        ),
        joined_row(
            game_id=2,
            season=2018,
            month=9,
            day=16,
            target=-1.0,
            away_distance_km=200.0,
        ),
        joined_row(
            game_id=3,
            season=2019,
            month=9,
            day=8,
            target=7.0,
            away_distance_km=300.0,
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-4.0,
            away_distance_km=400.0,
        ),
        joined_row(
            game_id=5,
            season=2020,
            month=9,
            day=13,
            target=2.0,
            away_distance_km=500.0,
        ),
        joined_row(
            game_id=6,
            season=2020,
            month=9,
            day=20,
            target=-6.0,
            away_distance_km=600.0,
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

    assert (
        len(
            predictions
        )
        == 4
    )

    assert (
        len(
            metrics["folds"]
        )
        == 2
    )

    assert (
        metrics[
            "aggregate_oof"
        ][
            "games"
        ]
        == 4
    )

    assert (
        metrics[
            "season_direction"
        ][
            "test_seasons"
        ]
        == 2
    )

    for fold in metrics[
        "folds"
    ]:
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
            == 128
        )


def test_walk_forward_uses_frozen_transformed_feature_counts() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=3.0,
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
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-4.0,
        ),
    ]

    metrics, predictions = evaluate_walk_forward(
        rows,
        (
            2018,
            2019,
        ),
    )

    assert (
        len(
            predictions
        )
        == 2
    )

    fold = metrics[
        "folds"
    ][
        0
    ]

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
        == 128
    )

    assert (
        fold[
            "control_transformed_feature_count"
        ]
        == 120
    )

    assert (
        fold[
            "treatment_transformed_feature_count"
        ]
        == 128
    )


def test_walk_forward_prediction_records_use_paired_improvement_identity() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=3.0,
            away_distance_km=100.0,
        ),
        joined_row(
            game_id=2,
            season=2018,
            month=9,
            day=16,
            target=-1.0,
            away_distance_km=200.0,
        ),
        joined_row(
            game_id=3,
            season=2019,
            month=9,
            day=8,
            target=7.0,
            away_distance_km=300.0,
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-4.0,
            away_distance_km=400.0,
        ),
    ]

    _, predictions = evaluate_walk_forward(
        rows,
        (
            2018,
            2019,
        ),
    )

    for row in predictions:
        assert (
            row[
                "absolute_error_improvement"
            ]
            == pytest.approx(
                row[
                    "control_absolute_error"
                ]
                - row[
                    "venue_travel_absolute_error"
                ]
            )
        )

        assert (
            row[
                "squared_error_improvement"
            ]
            == pytest.approx(
                row[
                    "control_squared_error"
                ]
                - row[
                    "venue_travel_squared_error"
                ]
            )
        )


def test_walk_forward_predictions_are_chronologically_sorted() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=0.0,
        ),
        joined_row(
            game_id=2,
            season=2018,
            month=9,
            day=16,
            target=1.0,
        ),
        joined_row(
            game_id=4,
            season=2019,
            month=9,
            day=15,
            target=-2.0,
        ),
        joined_row(
            game_id=3,
            season=2019,
            month=9,
            day=8,
            target=2.0,
        ),
    ]

    _, predictions = evaluate_walk_forward(
        rows,
        (
            2018,
            2019,
        ),
    )

    assert [
        row["game_id"]
        for row in predictions
    ] == [
        3,
        4,
    ]


def test_walk_forward_requires_every_requested_season() -> None:
    rows = [
        joined_row(
            game_id=1,
            season=2018,
            month=9,
            day=9,
            target=1.0,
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
            season=2020,
            month=9,
            day=13,
            target=2.0,
        ),
        joined_row(
            game_id=4,
            season=2020,
            month=9,
            day=20,
            target=-2.0,
        ),
    ]

    with pytest.raises(
        ValueError,
        match=(
            "No joined games for "
            "requested season 2019"
        ),
    ):
        evaluate_walk_forward(
            rows,
            (
                2018,
                2019,
                2020,
            ),
        )