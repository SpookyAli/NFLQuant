from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin_rest_ablation.dataset import (
    experiment_fingerprint,
    paired_arrays,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_rest_ablation.definitions import (
    PRIMARY_COHORT,
    REST_CONTEXT_VERSION,
)


def matrix_row(
    *,
    game_id: int = 1,
    season: int = 2018,
    kickoff: datetime | None = None,
) -> dict:
    kickoff = kickoff or datetime(
        2018,
        9,
        9,
        17,
        0,
        tzinfo=UTC,
    )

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
            "kickoff_at": kickoff,
            "home_team_id": 10,
            "away_team_id": 20,
            "source_fingerprint": f"matrix-{game_id}",
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "game_status": "final",
            "target_home_margin": 3.0,
        }
    )

    return row


def rest_row(
    game: dict,
    *,
    side: str,
    cold_start: bool = True,
) -> dict:
    home = side == "home"

    team_id = (
        game["home_team_id"]
        if home
        else game["away_team_id"]
    )

    opponent_id = (
        game["away_team_id"]
        if home
        else game["home_team_id"]
    )

    if cold_start:
        previous_game_id = None
        previous_kickoff = None
        rest_hours = None
        short_flag = None
        extended_flag = None
        prior_14 = 0
        prior_21 = 0
    else:
        previous_game_id = 999 if home else 998
        previous_kickoff = (
            game["kickoff_at"]
            - timedelta(days=7)
        )
        rest_hours = 168.0
        short_flag = False
        extended_flag = False
        prior_14 = 1
        prior_21 = 2

    return {
        "game_id": game["game_id"],
        "team_id": team_id,
        "opponent_team_id": opponent_id,
        "is_home": home,
        "season": game["season"],
        "target_kickoff_at": game["kickoff_at"],
        "feature_version": REST_CONTEXT_VERSION,
        "previous_game_id": previous_game_id,
        "previous_kickoff_at": previous_kickoff,
        "rest_hours_since_previous_kickoff": rest_hours,
        "short_rest_flag": short_flag,
        "extended_rest_flag": extended_flag,
        "games_in_prior_14_days": prior_14,
        "games_in_prior_21_days": prior_21,
        "source_fingerprint": (
            f"rest-{game['game_id']}-{side}"
        ),
    }


def rest_pair(
    game: dict,
    *,
    cold_start: bool = True,
) -> list[dict]:
    return [
        rest_row(
            game,
            side="home",
            cold_start=cold_start,
        ),
        rest_row(
            game,
            side="away",
            cold_start=cold_start,
        ),
    ]


def test_prepare_cohort_joins_exact_two_rest_rows() -> None:
    game = matrix_row()
    rows, summary = prepare_cohort(
        [game],
        rest_pair(
            game,
            cold_start=False,
        ),
        PRIMARY_COHORT,
    )

    assert len(rows) == 1
    assert summary["matrix_games"] == 1
    assert summary["joined_games"] == 1
    assert summary["rest_team_rows"] == 2

    row = rows[0]

    assert (
        row["home_rest_hours_since_previous_kickoff"]
        == 168.0
    )
    assert (
        row["away_rest_hours_since_previous_kickoff"]
        == 168.0
    )


def test_cold_start_is_retained_as_missing_rest_values() -> None:
    game = matrix_row()

    rows, summary = prepare_cohort(
        [game],
        rest_pair(
            game,
            cold_start=True,
        ),
        PRIMARY_COHORT,
    )

    control, treatment = paired_arrays(rows)

    assert control.shape == (1, 120)
    assert treatment.shape == (1, 130)

    assert np.isnan(
        treatment[0, 120:123]
    ).all()
    assert treatment[0, 123] == 0.0
    assert treatment[0, 124] == 0.0

    assert np.isnan(
        treatment[0, 125:128]
    ).all()
    assert treatment[0, 128] == 0.0
    assert treatment[0, 129] == 0.0

    assert summary["cold_start_team_rows"] == 2


def test_missing_rest_team_row_fails() -> None:
    game = matrix_row()

    with pytest.raises(
        ValueError,
        match="exactly two Rest Context rows",
    ):
        prepare_cohort(
            [game],
            rest_pair(game)[:1],
            PRIMARY_COHORT,
        )


def test_wrong_rest_orientation_fails() -> None:
    game = matrix_row()
    rows = rest_pair(game)

    rows[0]["is_home"] = False

    with pytest.raises(
        ValueError,
        match="join integrity",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_wrong_rest_target_kickoff_fails() -> None:
    game = matrix_row()
    rows = rest_pair(game)

    rows[0]["target_kickoff_at"] += timedelta(
        minutes=1
    )

    with pytest.raises(
        ValueError,
        match="target kickoff mismatch",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_cold_start_must_have_zero_counts() -> None:
    game = matrix_row()
    rows = rest_pair(game)

    rows[0]["games_in_prior_14_days"] = 1
    rows[0]["games_in_prior_21_days"] = 1

    with pytest.raises(
        ValueError,
        match="cold start must have zero counts",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_rest_hours_must_match_kickoffs() -> None:
    game = matrix_row()
    rows = rest_pair(
        game,
        cold_start=False,
    )

    rows[0]["rest_hours_since_previous_kickoff"] = 167.0

    with pytest.raises(
        ValueError,
        match="Rest hours do not match kickoffs",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_rest_flags_must_match_thresholds() -> None:
    game = matrix_row()
    rows = rest_pair(
        game,
        cold_start=False,
    )

    rows[0]["short_rest_flag"] = True

    with pytest.raises(
        ValueError,
        match="short-rest flag mismatch",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_21_day_count_cannot_be_below_14_day_count() -> None:
    game = matrix_row()
    rows = rest_pair(
        game,
        cold_start=False,
    )

    rows[0]["games_in_prior_14_days"] = 2
    rows[0]["games_in_prior_21_days"] = 1

    with pytest.raises(
        ValueError,
        match="below 14-day count",
    ):
        prepare_cohort(
            [game],
            rows,
            PRIMARY_COHORT,
        )


def test_experiment_fingerprint_is_order_stable() -> None:
    first = matrix_row(
        game_id=1,
    )
    second = matrix_row(
        game_id=2,
        kickoff=datetime(
            2018,
            9,
            16,
            17,
            0,
            tzinfo=UTC,
        ),
    )

    first_rows, _ = prepare_cohort(
        [first],
        rest_pair(first),
        PRIMARY_COHORT,
    )
    second_rows, _ = prepare_cohort(
        [second],
        rest_pair(second),
        PRIMARY_COHORT,
    )

    rows = first_rows + second_rows

    assert experiment_fingerprint(
        rows
    ) == experiment_fingerprint(
        list(reversed(rows))
    )


def test_experiment_fingerprint_changes_with_rest_value() -> None:
    game = matrix_row()

    rows, _ = prepare_cohort(
        [game],
        rest_pair(game),
        PRIMARY_COHORT,
    )

    before = experiment_fingerprint(rows)

    changed = [
        dict(rows[0])
    ]

    changed[0]["home_games_in_prior_14_days"] = 1

    assert experiment_fingerprint(
        changed
    ) != before

def test_rest_hours_use_absolute_time_across_dst_transition() -> None:
    timezone = ZoneInfo(
        "America/Mexico_City"
    )

    target = datetime(
        2018,
        10,
        28,
        11,
        0,
        tzinfo=timezone,
    )

    game = matrix_row(
        game_id=108,
        season=2018,
        kickoff=target,
    )

    rows = rest_pair(
        game,
        cold_start=False,
    )

    previous = datetime(
        2018,
        10,
        21,
        12,
        0,
        tzinfo=timezone,
    )

    for row in rows:
        row["previous_kickoff_at"] = previous
        row["rest_hours_since_previous_kickoff"] = 168.0
        row["short_rest_flag"] = False
        row["extended_rest_flag"] = False

    joined, _ = prepare_cohort(
        [game],
        rows,
        PRIMARY_COHORT,
    )

    assert len(joined) == 1
    assert (
        joined[0][
            "home_rest_hours_since_previous_kickoff"
        ]
        == 168.0
    )
    assert (
        joined[0][
            "away_rest_hours_since_previous_kickoff"
        ]
        == 168.0
    )