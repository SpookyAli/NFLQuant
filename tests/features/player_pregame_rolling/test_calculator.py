"""Synthetic rolling arithmetic and temporal boundaries; no operational resources."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta, timezone
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.player_game_usage.definitions import PLAYER_GAME_USAGE_VERSION
from nfl_quant.features.player_game_usage.definitions import RATIO_METRICS as USAGE_RATIOS
from nfl_quant.features.player_game_usage.definitions import (
    REQUIRED_FIELDS as USAGE_REQUIRED_FIELDS,
)
from nfl_quant.features.player_pregame_rolling.calculator import calculate_player_pregame_rolling
from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    CONTEXT_FIELDS,
    FEATURE_FIELDS,
    HISTORY_FIELDS,
    PLAYER_PREGAME_ROLLING_VERSION,
    RATIO_METRICS,
    WINDOW_METRICS,
    WINDOW_SIZES,
)

BASE = datetime(2026, 9, 1, tzinfo=UTC)


def history_row(game_id=1, **changes):
    kickoff = BASE + timedelta(days=game_id)
    return (
        dict(
            game_id=game_id,
            player_id=8,
            team_id=2,
            season=2026,
            season_phase="regular",
            kickoff_at=kickoff,
            completed_at=kickoff + timedelta(hours=3),
            available_at=kickoff + timedelta(hours=4),
            targets=0,
            receptions=0,
            receiving_yards=0,
            receiving_tds=0,
            carries=0,
            rushing_yards=0,
            rushing_tds=0,
        )
        | changes
    )


def target(**changes):
    kickoff = BASE + timedelta(days=20)
    return (
        dict(
            game_id=100,
            player_id=8,
            team_id=9,
            season=2026,
            season_phase="regular",
            kickoff_at=kickoff,
            information_cutoff_at=kickoff - timedelta(hours=1),
        )
        | changes
    )


def calculate(history, **changes):
    return calculate_player_pregame_rolling(history, [target(**changes)])[0]


def test_hand_calculated_all_sixteen_metrics_and_output_schema():
    rows = [
        history_row(
            1,
            targets=2,
            receptions=1,
            receiving_yards=10,
            receiving_tds=1,
            carries=1,
            rushing_yards=5,
        ),
        history_row(
            2,
            targets=4,
            receptions=3,
            receiving_yards=30,
            carries=2,
            rushing_yards=6,
            rushing_tds=1,
        ),
        history_row(3, receiving_yards=7, receiving_tds=1, carries=1, rushing_yards=-2),
    ]
    expected = (
        2,
        4 / 3,
        4 / 3,
        10 / 3,
        8 / 3,
        47 / 3,
        3,
        56 / 3,
        2 / 3,
        1 / 3,
        1,
        2 / 3,
        47 / 6,
        47 / 4,
        9 / 4,
        7,
    )
    actual = calculate(rows)
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 3
        for name, value in zip(WINDOW_METRICS, expected, strict=True):
            assert actual[f"{window}_{name}"] == pytest.approx(value)
    assert actual["l3_catch_rate"] != pytest.approx((0.5 + 0.75) / 2)
    assert tuple(actual) == FEATURE_FIELDS
    assert len(actual) == 60
    assert actual["feature_version"] == PLAYER_PREGAME_ROLLING_VERSION
    assert actual["source_feature_version"] == PLAYER_GAME_USAGE_VERSION


def test_empty_history_has_zero_counts_and_only_undefined_aggregates():
    actual = calculate([])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 0
        assert all(actual[f"{window}_{name}"] is None for name in WINDOW_METRICS)


@pytest.mark.parametrize("count", [1, 2, 3, 4, 5, 7])
def test_partial_exact_and_overfilled_windows_use_latest_observations(count):
    rows = [
        history_row(i, targets=i, receptions=i, receiving_yards=10 * i) for i in range(1, count + 1)
    ]
    actual = calculate(reversed(rows))
    for window, limit in WINDOW_SIZES.items():
        size = count if limit is None else min(count, limit)
        assert actual[f"{window}_games"] == size
        assert actual[f"{window}_avg_targets"] == count - (size - 1) / 2
        assert actual[f"{window}_yards_per_target"] == 10


def test_observed_zero_rows_count_but_missing_games_are_not_fabricated():
    actual = calculate([history_row(1), history_row(4)])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 2
        for name in AVERAGE_METRICS:
            assert actual[f"{window}_avg_{name}"] == 0.0
        assert all(actual[f"{window}_{name}"] is None for name in RATIO_METRICS)
    no_catches = calculate([history_row(targets=4)])
    assert no_catches["l3_catch_rate"] == no_catches["l3_yards_per_target"] == 0.0
    assert no_catches["l3_yards_per_reception"] is None


def test_signed_yards_and_source_permitted_catch_rate_above_one():
    actual = calculate(
        [history_row(targets=1, receptions=2, receiving_yards=-4, carries=1, rushing_yards=-3)]
    )
    assert actual["l3_avg_scrimmage_yards"] == -7
    assert actual["l3_catch_rate"] == 2.0
    assert actual["l3_yards_per_target"] == -4
    assert actual["l3_yards_per_reception"] == -2
    assert actual["l3_yards_per_carry"] == -3
    assert actual["l3_yards_per_touch"] == pytest.approx(-7 / 3)


def test_lateral_production_is_preserved_without_fabricating_denominators():
    actual = calculate([history_row(receiving_yards=12, receiving_tds=1)])
    assert actual["l3_avg_scrimmage_yards"] == 12
    assert actual["l3_avg_scrimmage_touchdowns"] == 1
    assert all(actual[f"l3_{name}"] is None for name in RATIO_METRICS)


def test_same_player_old_team_history_is_retained():
    actual = calculate(
        [history_row(1, team_id=1, targets=2), history_row(2, team_id=2, targets=4)], team_id=9
    )
    assert actual["l3_games"] == 2
    assert actual["l3_avg_targets"] == 3
    assert actual["team_id"] == 9


@pytest.mark.parametrize("phase", ["preseason", "postseason"])
def test_nonregular_history_and_targets_are_excluded(phase):
    rows = [history_row(1, targets=2), history_row(2, season_phase=phase, targets=99)]
    assert calculate(rows)["season_games"] == 1
    assert calculate(rows, season_phase=phase)["season_games"] == 0


def test_other_seasons_and_players_are_excluded():
    actual = calculate(
        [
            history_row(1),
            history_row(2, season=2025),
            history_row(3, season=2027),
            history_row(4, player_id=9),
        ]
    )
    assert actual["season_games"] == 1


def test_target_game_is_excluded_even_with_earlier_stale_kickoff():
    stale = dict(history_row(1, targets=99), game_id=100)
    actual = calculate([stale, history_row(2, targets=2)])
    assert actual["l3_games"] == 1
    assert actual["l3_avg_targets"] == 2


@pytest.mark.parametrize("days", [20, 21])
def test_equal_and_future_kickoffs_are_excluded(days):
    kickoff = BASE + timedelta(days=days)
    row = history_row(
        kickoff_at=kickoff,
        completed_at=kickoff + timedelta(hours=3),
        available_at=kickoff + timedelta(hours=4),
    )
    assert calculate([row])["season_games"] == 0


@pytest.mark.parametrize("field", ["completed_at", "available_at"])
@pytest.mark.parametrize("offset", [timedelta(0), timedelta(microseconds=1)])
def test_completion_and_availability_at_or_after_cutoff_are_excluded(field, offset):
    cutoff = target()["information_cutoff_at"]
    row = history_row(available_at=cutoff + offset)
    row[field] = cutoff + offset
    assert calculate([row])["l3_games"] == 0


def test_completion_and_availability_just_before_cutoff_are_eligible():
    before = target()["information_cutoff_at"] - timedelta(microseconds=1)
    assert calculate([history_row(completed_at=before, available_at=before)])["l3_games"] == 1


def test_later_statistic_version_only_enters_later_prediction_contexts():
    kickoff = target()["kickoff_at"]
    rows = [history_row(available_at=kickoff - timedelta(hours=2))]
    contexts = [
        target(information_cutoff_at=kickoff - timedelta(hours=6)),
        target(),
        target(player_id=9),
        target(game_id=101),
    ]
    output = calculate_player_pregame_rolling(rows, reversed(contexts))
    assert [(r["game_id"], r["player_id"], r["l3_games"]) for r in output] == [
        (100, 8, 0),
        (100, 8, 1),
        (100, 9, 0),
        (101, 8, 1),
    ]


def test_kickoff_order_and_game_id_tie_break_are_stable_in_utc():
    rows = [
        dict(history_row(i, targets=i), kickoff_at=BASE + timedelta(days=1)) for i in range(1, 5)
    ]
    expected = calculate(rows)
    assert expected["l3_avg_targets"] == 3
    local = [
        dict(
            row,
            **{
                name: row[name].astimezone(timezone(timedelta(hours=-5)))
                for name in ("kickoff_at", "completed_at", "available_at")
            },
        )
        for row in reversed(rows)
    ]
    context = target()
    for name in ("kickoff_at", "information_cutoff_at"):
        context[name] = context[name].astimezone(timezone(timedelta(hours=9)))
    assert calculate_player_pregame_rolling(local, [context]) == [expected]
    assert expected["target_kickoff_at"].tzinfo is UTC
    assert expected["information_cutoff_at"].tzinfo is UTC


@pytest.mark.parametrize("field", ["kickoff_at", "completed_at", "available_at"])
@pytest.mark.parametrize("bad", [None, True, "2026-09-01", datetime(2026, 9, 1), date(2026, 9, 1)])
def test_invalid_history_timestamps_are_rejected(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([history_row(**{field: bad})])


@pytest.mark.parametrize("field", ["kickoff_at", "information_cutoff_at"])
@pytest.mark.parametrize("bad", [None, True, "2026-09-01", datetime(2026, 9, 1)])
def test_invalid_context_timestamps_are_rejected(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([], **{field: bad})


def test_datetime_not_representable_in_utc_is_rejected():
    with pytest.raises(ValueError, match="information_cutoff_at"):
        calculate([], information_cutoff_at=datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=14))))


@pytest.mark.parametrize("offset", [timedelta(0), -timedelta(microseconds=1)])
def test_completion_must_follow_kickoff(offset):
    row = history_row()
    row["completed_at"] = row["kickoff_at"] + offset
    with pytest.raises(ValueError, match="kickoff_at < completed_at"):
        calculate([row])


def test_availability_cannot_precede_completion():
    row = history_row()
    row["available_at"] = row["completed_at"] - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="completed_at <= available_at"):
        calculate([row])


def test_cutoff_at_target_kickoff_is_valid_but_later_cutoff_is_rejected():
    kickoff = target()["kickoff_at"]
    assert calculate([history_row()], information_cutoff_at=kickoff)["l3_games"] == 1
    with pytest.raises(ValueError, match="information_cutoff_at"):
        calculate([], information_cutoff_at=kickoff + timedelta(microseconds=1))


@pytest.mark.parametrize("field", HISTORY_FIELDS)
def test_missing_history_fields_are_not_inferred(field):
    row = history_row()
    del row[field]
    with pytest.raises(ValueError, match=field):
        calculate([row])


@pytest.mark.parametrize("field", CONTEXT_FIELDS)
def test_missing_context_fields_are_rejected(field):
    context = target()
    del context[field]
    with pytest.raises(ValueError, match=field):
        calculate_player_pregame_rolling([], [context])


@pytest.mark.parametrize(
    "field, bad",
    [
        ("targets", True),
        ("receptions", np.bool_(False)),
        ("receiving_tds", -1),
        ("carries", 1.0),
        ("rushing_yards", None),
        ("receiving_yards", 2**31),
        ("game_id", False),
        ("player_id", 0),
        ("team_id", "2"),
        ("season", True),
        ("season_phase", "REG"),
    ],
)
def test_invalid_history_values_reuse_source_domains(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([history_row(**{field: bad})])


@pytest.mark.parametrize(
    "field, bad",
    [
        ("game_id", True),
        ("player_id", 1.0),
        ("team_id", 0),
        ("season", "2026"),
        ("season", np.bool_(True)),
        ("season", 1919),
        ("season_phase", None),
        ("season_phase", "REG"),
    ],
)
def test_invalid_context_values_are_rejected(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([], **{field: bad})


def test_invalid_ineligible_history_is_still_validated():
    with pytest.raises(ValueError, match="available_at"):
        calculate([history_row(player_id=99, available_at=None)])


@pytest.mark.parametrize(
    "changes", [{}, {"team_id": 9}, {"season": 2025}, {"available_at": BASE + timedelta(days=10)}]
)
def test_duplicate_history_grain_cannot_be_escaped_with_metadata(changes):
    row = history_row()
    with pytest.raises(ValueError, match="Duplicate player-game"):
        calculate([row, dict(row, **changes)])


@pytest.mark.parametrize(
    "changes", [{}, {"team_id": 2}, {"season": 2025}, {"kickoff_at": BASE + timedelta(days=21)}]
)
def test_duplicate_context_grain_ignores_team_season_and_kickoff_differences(changes):
    context = target()
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_player_pregame_rolling([], [context, dict(context, **changes)])


def test_equivalent_cutoff_instants_are_duplicate_contexts():
    context = target()
    other = dict(
        context,
        information_cutoff_at=context["information_cutoff_at"].astimezone(
            timezone(timedelta(hours=2))
        ),
    )
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_player_pregame_rolling([], [context, other])


def test_inputs_remain_unchanged_and_outputs_are_fresh():
    row = history_row(
        targets=np.int64(3), opportunities=999, touches=999, metadata={"notes": ["synthetic"]}
    )
    context = target(season=np.int64(2026))
    before = deepcopy((row, context))
    expected = calculate_player_pregame_rolling(
        [MappingProxyType(row)], [MappingProxyType(context)]
    )
    assert expected[0]["l3_avg_opportunities"] == 3
    assert type(expected[0]["season"]) is int
    assert (row, context) == before
    actual = calculate_player_pregame_rolling([row], [context])
    actual[0]["l3_avg_targets"] = 999
    assert calculate_player_pregame_rolling([row], [context]) == expected
    assert (row, context) == before


def test_shuffled_input_is_deterministic_for_multiple_players_and_contexts():
    rows = [history_row(i, player_id=player, targets=i) for player in (8, 9) for i in range(1, 8)]
    contexts = [target(player_id=player, game_id=game) for player in (8, 9) for game in (100, 101)]
    expected = calculate_player_pregame_rolling(rows, contexts)
    random = Random(42)
    for _ in range(4):
        random.shuffle(rows)
        random.shuffle(contexts)
        assert calculate_player_pregame_rolling(iter(rows), iter(contexts)) == expected


def test_contracts_are_reused_and_ratios_are_not_rounded():
    assert HISTORY_FIELDS[: len(USAGE_REQUIRED_FIELDS)] == USAGE_REQUIRED_FIELDS
    assert RATIO_METRICS is USAGE_RATIOS
    actual = calculate([history_row(targets=3, receptions=1, receiving_yards=1)])
    assert actual["l3_catch_rate"] == 1 / 3
    assert actual["l3_yards_per_target"] == 1 / 3


@pytest.mark.parametrize("bad", [None, 1, "row", b"row", {}])
@pytest.mark.parametrize("field", ["history", "contexts"])
def test_invalid_batch_type(bad, field):
    args = dict(history=[], contexts=[])
    args[field] = bad
    with pytest.raises(ValueError, match="iterable"):
        calculate_player_pregame_rolling(**args)


@pytest.mark.parametrize("bad", [None, 1, "row", []])
@pytest.mark.parametrize("field", ["history", "contexts"])
def test_invalid_row_type(bad, field):
    args = dict(history=[], contexts=[])
    args[field] = [bad]
    with pytest.raises(ValueError, match="mapping"):
        calculate_player_pregame_rolling(**args)


def test_empty_contexts_and_validation_without_targets():
    assert calculate_player_pregame_rolling([history_row()], []) == []
    with pytest.raises(ValueError, match="available_at"):
        calculate_player_pregame_rolling([history_row(available_at=None)], [])


def test_latest_window_follows_kickoff_not_game_id():
    rows = [dict(history_row(i, targets=i), game_id=20 - i) for i in range(1, 5)]
    actual = calculate(reversed(rows))
    assert actual["l3_games"] == 3
    assert actual["l3_avg_targets"] == 3
    assert actual["season_avg_targets"] == 2.5


def test_invalid_input_does_not_mutate_valid_history_or_contexts():
    rows = [history_row(1, metadata={"notes": ["synthetic"]}), history_row(2, targets=None)]
    contexts = [target()]
    before = deepcopy((rows, contexts))
    with pytest.raises(ValueError, match="targets"):
        calculate_player_pregame_rolling(rows, contexts)
    assert (rows, contexts) == before
