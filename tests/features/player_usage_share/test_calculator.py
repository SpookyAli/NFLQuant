"""Synthetic PA-04 ratios, coverage and shared point-in-time population controls."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta, timezone
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.player_game_usage.definitions import PLAYER_GAME_USAGE_VERSION, STAT_FIELDS
from nfl_quant.features.player_pregame_rolling import selection
from nfl_quant.features.player_pregame_rolling.calculator import calculate_player_pregame_rolling
from nfl_quant.features.player_pregame_rolling.definitions import FEATURE_FIELDS as ROLLING_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import WINDOW_SIZES
from nfl_quant.features.player_production_consistency.calculator import (
    calculate_player_production_consistency,
)
from nfl_quant.features.player_usage_share.calculator import (
    calculate_player_game_usage_share,
    calculate_player_pregame_usage_share,
)
from nfl_quant.features.player_usage_share.definitions import (
    GAME_FEATURE_FIELDS,
    PLAYER_GAME_USAGE_SHARE_VERSION,
    PLAYER_PREGAME_USAGE_SHARE_VERSION,
    PREGAME_FEATURE_FIELDS,
    SHARE_STATISTICS,
    TEAM_TOTAL_FIELDS,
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


def team_row(game_id=1, **changes):
    return (
        dict(
            game_id=game_id,
            team_id=2,
            targets=40,
            receptions=30,
            receiving_yards=300,
            receiving_tds=3,
            carries=20,
            rushing_yards=100,
            rushing_tds=2,
            available_at=BASE + timedelta(days=game_id, hours=4),
            denominator_source="synthetic-complete-v1",
            coverage_complete=True,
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


def rolling(rows, totals, **changes):
    return calculate_player_pregame_usage_share(rows, [target(**changes)], totals)[0]


def run(mode, rows, totals):
    if mode == "game":
        return calculate_player_game_usage_share(rows, totals)
    return calculate_player_pregame_usage_share(rows, [target()], totals)


def test_all_eleven_hand_calculated_shares_and_both_output_schemas():
    player = history_row(
        targets=8,
        receptions=6,
        receiving_yards=75,
        receiving_tds=1,
        carries=4,
        rushing_yards=12,
        rushing_tds=1,
    )
    expected = (0.2, 0.2, 0.2, 0.2, 0.2, 0.25, 0.12, 87 / 400, 1 / 3, 0.5, 0.4)
    game = calculate_player_game_usage_share([player], [team_row()])[0]
    pregame = rolling([player], [team_row()])
    assert tuple(game) == GAME_FEATURE_FIELDS
    assert len(game) == len(set(GAME_FEATURE_FIELDS)) == 20
    assert tuple(pregame) == PREGAME_FEATURE_FIELDS
    assert len(pregame) == len(set(PREGAME_FEATURE_FIELDS)) == 48
    assert pregame["feature_version"] == PLAYER_PREGAME_USAGE_SHARE_VERSION
    assert game["feature_version"] == PLAYER_GAME_USAGE_SHARE_VERSION
    assert (
        pregame["source_feature_version"]
        == game["source_feature_version"]
        == PLAYER_GAME_USAGE_VERSION
    )
    assert PREGAME_FEATURE_FIELDS[:9] == ROLLING_FIELDS[:9]
    assert len(SHARE_STATISTICS) == 11
    for name, value in zip(SHARE_STATISTICS, expected, strict=True):
        assert game[name] == pytest.approx(value)
        for window in WINDOW_SIZES:
            assert pregame[f"{window}_{name}"] == pytest.approx(value)
            assert pregame[f"{window}_games"] == pregame[f"{window}_paired_games"] == 1
    assert game["denominator_present"] is True
    assert game["denominator_coverage_complete"] is True
    assert game["denominator_source"] == "synthetic-complete-v1"
    assert game["denominator_available_at"] == team_row()["available_at"]


@pytest.mark.parametrize(
    "production, target_share, carry_share",
    [
        ({"targets": 4, "receptions": 3, "receiving_yards": 40}, 0.1, 0),
        ({"carries": 5, "rushing_yards": 25}, 0, 0.25),
        ({"targets": 4, "carries": 5}, 0.1, 0.25),
    ],
)
def test_receiving_rushing_and_combined_production(production, target_share, carry_share):
    game = calculate_player_game_usage_share([history_row(**production)], [team_row()])[0]
    assert game["target_share"] == target_share
    assert game["carry_share"] == carry_share


def test_missing_denominator_preserves_players_and_does_not_borrow_another_key():
    rows = [history_row(2), history_row(1), history_row(1, player_id=9)]
    totals = [team_row(1, team_id=9), team_row(3)]
    result = calculate_player_game_usage_share(rows, totals)
    assert [(r["game_id"], r["player_id"]) for r in result] == [(1, 8), (1, 9), (2, 8)]
    for game in result:
        assert game["denominator_present"] is False
        for name in (
            "denominator_source",
            "denominator_available_at",
            "denominator_coverage_complete",
        ):
            assert game[name] is None
        assert all(game[name] is None for name in SHARE_STATISTICS)


def test_multiple_players_use_full_explicit_totals_instead_of_summing_supplied_players():
    rows = [history_row(player_id=8, targets=2), history_row(player_id=9, targets=3)]
    games = calculate_player_game_usage_share(rows, [team_row(targets=20)])
    assert [r["target_share"] for r in games] == [0.1, 0.15]


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize("field", TEAM_TOTAL_FIELDS)
def test_missing_denominator_fields_are_rejected(mode, field):
    total = team_row()
    del total[field]
    with pytest.raises(ValueError, match=field):
        run(mode, [history_row()], [total])


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize("field", STAT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, np.bool_(False), 1.0, "1"])
def test_team_statistics_require_strict_integers(mode, field, bad):
    with pytest.raises(ValueError, match=field):
        run(mode, [history_row()], [team_row(**{field: bad})])


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize("field", ["game_id", "team_id"])
@pytest.mark.parametrize("bad", [None, True, np.bool_(True), 1.0, "1", 0, 2**63])
def test_team_id_types_and_bounds(mode, field, bad):
    with pytest.raises(ValueError, match=field):
        run(mode, [history_row()], [dict(team_row(), **{field: bad})])


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize("field", STAT_FIELDS)
def test_team_statistic_overflow_is_rejected(mode, field):
    with pytest.raises(ValueError, match=field):
        run(mode, [history_row()], [team_row(**{field: 2**63})])


@pytest.mark.parametrize(
    "field", ["targets", "receptions", "carries", "receiving_tds", "rushing_tds"]
)
def test_negative_team_counts_are_rejected(field):
    with pytest.raises(ValueError, match=field):
        rolling([history_row()], [team_row(**{field: -1})])


@pytest.mark.parametrize("field", ["receiving_yards", "rushing_yards"])
def test_team_yardage_underflow_is_rejected(field):
    with pytest.raises(ValueError, match=field):
        rolling([history_row()], [team_row(**{field: -(2**63) - 1})])


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize("coverage", [False, None, 1, "True", np.bool_(True)])
def test_only_explicit_complete_boolean_coverage_is_accepted(mode, coverage):
    with pytest.raises(ValueError, match="coverage_complete"):
        run(mode, [history_row()], [team_row(coverage_complete=coverage)])


@pytest.mark.parametrize("source", [None, "", "  ", True, 1])
def test_denominator_source_must_be_nonblank_text(source):
    with pytest.raises(ValueError, match="denominator_source"):
        rolling([history_row()], [team_row(denominator_source=source)])


@pytest.mark.parametrize(
    "bad",
    [
        None,
        True,
        "2026-09-01",
        datetime(2026, 9, 1),
        date(2026, 9, 1),
        datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=14))),
    ],
)
def test_denominator_availability_must_be_aware_and_representable_in_utc(bad):
    with pytest.raises(ValueError, match="available_at"):
        rolling([history_row()], [team_row(available_at=bad)])


@pytest.mark.parametrize(
    "changes",
    [{}, {"denominator_source": "another-version"}, {"available_at": BASE + timedelta(days=10)}],
)
def test_duplicate_denominator_versions_are_rejected(changes):
    total = team_row()
    with pytest.raises(ValueError, match="Duplicate team-game denominator"):
        rolling([history_row()], [total, dict(total, **changes)])


def test_int64_team_bounds_supported_numpy_integrals_and_unbounded_derived_sums():
    maximum = 2**63 - 1
    player_max = 2**31 - 1
    player = history_row(
        targets=player_max,
        receptions=player_max,
        carries=player_max,
        receiving_yards=-1,
        team_id=np.int64(maximum),
    )
    total = team_row(
        team_id=np.int64(maximum), **{field: np.int64(maximum) for field in STAT_FIELDS}
    )
    total["receiving_yards"] = np.int64(-(2**63))
    actual = calculate_player_game_usage_share([player], [total])[0]
    assert type(actual["team_id"]) is int
    assert actual["opportunity_share"] == (2 * player_max) / (2 * maximum)
    assert actual["touch_share"] == (2 * player_max) / (2 * maximum)
    assert actual["receiving_yard_share"] == 1 / (2**63)
    assert actual["scrimmage_yard_share"] == 1


@pytest.mark.parametrize("mode", ["game", "pregame"])
@pytest.mark.parametrize(
    "field", ["targets", "receptions", "carries", "receiving_tds", "rushing_tds"]
)
def test_individual_counts_cannot_exceed_complete_team_totals(mode, field):
    with pytest.raises(ValueError, match=field):
        run(mode, [history_row(**{field: 1})], [team_row(**{field: 0})])


def test_zero_denominators_and_lateral_production_are_not_reinterpreted():
    total = team_row(**dict.fromkeys(STAT_FIELDS, 0))
    player = history_row(receiving_yards=12, receiving_tds=1)
    total["receiving_tds"] = 1
    game = calculate_player_game_usage_share([player], [total])[0]
    assert game["target_share"] is game["reception_share"] is None
    assert game["receiving_yard_share"] is None
    assert game["receiving_td_share"] == game["scrimmage_td_share"] == 1
    result = rolling([player], [total])
    assert result["season_paired_games"] == 1
    assert result["season_receiving_yard_share"] is None
    above_one = calculate_player_game_usage_share(
        [history_row(targets=1, receptions=2)], [team_row(targets=1, receptions=2)]
    )[0]
    assert above_one["target_share"] == above_one["reception_share"] == 1


@pytest.mark.parametrize(
    "player_yards, team_yards, expected",
    [
        (-4, -2, 2),
        (4, -2, -2),
        (-4, 2, -2),
        (12, 10, 1.2),
    ],
)
def test_signed_net_yardage_ratios_are_not_clipped(player_yards, team_yards, expected):
    player, team = history_row(receiving_yards=player_yards), team_row(receiving_yards=team_yards)
    assert (
        calculate_player_game_usage_share([player], [team])[0]["receiving_yard_share"] == expected
    )
    assert rolling([player], [team])["season_receiving_yard_share"] == expected


def test_signed_denominator_cancellation_returns_none_and_preserves_pairs():
    rows = [history_row(1, receiving_yards=3), history_row(2, receiving_yards=5)]
    totals = [
        team_row(1, receiving_yards=10, rushing_yards=0),
        team_row(2, receiving_yards=-10, rushing_yards=0),
    ]
    actual = rolling(rows, totals)
    assert actual["season_paired_games"] == 2
    assert actual["season_receiving_yard_share"] is None
    assert actual["season_scrimmage_yard_share"] is None


def test_ratios_use_only_paired_numerators_and_are_ratios_of_sums():
    rows = [history_row(1, targets=2), history_row(2, targets=9), history_row(3, targets=100)]
    totals = [team_row(1, targets=4), team_row(2, targets=36)]
    actual = rolling(rows, totals)
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 3
        assert actual[f"{window}_paired_games"] == 2
        assert actual[f"{window}_target_share"] == 11 / 40
        assert actual[f"{window}_target_share"] != (2 / 4 + 9 / 36) / 2


def test_missing_denominators_do_not_extend_selected_windows():
    rows = [history_row(i, targets=value) for i, value in enumerate([8, 4, 2, 1], 1)]
    actual = rolling(rows, [team_row(1, targets=8), team_row(2, targets=8)])
    assert actual["l3_games"] == 3
    assert actual["l3_paired_games"] == 1
    assert actual["l3_target_share"] == 0.5
    assert actual["l5_games"] == actual["season_games"] == 4
    assert actual["l5_paired_games"] == actual["season_paired_games"] == 2
    assert actual["season_target_share"] == 12 / 16


@pytest.mark.parametrize("history", [[], [history_row()]])
def test_empty_paired_populations_have_no_defined_shares(history):
    actual = rolling(history, [])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == len(history)
        assert actual[f"{window}_paired_games"] == 0
        assert all(actual[f"{window}_{name}"] is None for name in SHARE_STATISTICS)


def test_observed_zero_player_and_team_statistics_are_valid_pairs():
    totals = [team_row(i, **dict.fromkeys(STAT_FIELDS, 0)) for i in (1, 2)]
    actual = rolling([history_row(1), history_row(2)], totals)
    assert actual["season_games"] == actual["season_paired_games"] == 2
    assert all(actual[f"season_{name}"] is None for name in SHARE_STATISTICS)


def test_same_season_team_changes_join_historical_team_not_target_team():
    rows = [history_row(1, team_id=2, targets=2), history_row(2, team_id=3, targets=4)]
    decoys = [team_row(1, team_id=9, targets=400), team_row(2, team_id=9, targets=800)]
    totals = [team_row(1, team_id=2, targets=4), team_row(2, team_id=3, targets=8), *decoys]
    actual = rolling(rows, totals, team_id=9)
    assert actual["season_games"] == actual["season_paired_games"] == 2
    assert actual["season_target_share"] == 0.5
    assert rolling(rows, decoys)["season_paired_games"] == 0


@pytest.mark.parametrize("offset", [timedelta(0), timedelta(microseconds=1), timedelta(hours=1)])
def test_team_version_at_or_after_cutoff_is_not_paired(offset):
    total = team_row(available_at=target()["information_cutoff_at"] + offset)
    actual = rolling([history_row(targets=2)], [total])
    assert actual["season_games"] == 1
    assert actual["season_paired_games"] == 0
    assert all(actual[f"season_{name}"] is None for name in SHARE_STATISTICS)
    assert (
        calculate_player_game_usage_share([history_row(targets=2)], [total])[0]["target_share"]
        == 0.05
    )


def test_team_version_just_before_cutoff_is_eligible():
    total = team_row(available_at=target()["information_cutoff_at"] - timedelta(microseconds=1))
    assert rolling([history_row()], [total])["l3_paired_games"] == 1


def test_team_clock_can_equal_completion_and_precede_player_stat_availability():
    row = history_row(available_at=BASE + timedelta(days=2))
    total = team_row(available_at=row["completed_at"])
    assert rolling([row], [total])["l3_paired_games"] == 1


def test_team_availability_before_completion_is_rejected():
    row = history_row()
    total = team_row(available_at=row["completed_at"] - timedelta(microseconds=1))
    with pytest.raises(ValueError, match="available_at.*completed_at"):
        rolling([row], [total])


def test_matched_count_contradiction_is_rejected_even_when_team_version_is_late():
    total = team_row(targets=0, available_at=target()["kickoff_at"])
    with pytest.raises(ValueError, match="targets"):
        rolling([history_row(targets=1)], [total])


def test_same_underlying_observations_as_pa02_and_pa03_at_multiple_cutoffs(monkeypatch):
    rows = [history_row(i, targets=i, team_id=2 if i <= 3 else 3) for i in range(1, 7)]
    rows[4]["available_at"] = BASE + timedelta(days=7)
    rows += [
        dict(history_row(1), game_id=100),
        dict(history_row(2), game_id=70, player_id=9),
        dict(history_row(2), game_id=71, season_phase="postseason"),
    ]
    contexts = [
        target(information_cutoff_at=BASE + timedelta(days=7)),
        target(information_cutoff_at=BASE + timedelta(days=8)),
        target(player_id=9),
    ]
    totals = [team_row(i, team_id=2 if i <= 3 else 3, targets=20) for i in range(1, 6)]
    totals[4]["available_at"] = BASE + timedelta(days=8)
    totals.append(dict(team_row(2), game_id=70))
    original = selection.select_player_pregame_windows
    populations = []

    def observe(history, contexts):
        selected = original(history, contexts)
        populations.append(deepcopy(selected))
        return selected

    monkeypatch.setattr(selection, "select_player_pregame_windows", observe)
    average = calculate_player_pregame_rolling(rows, contexts)
    consistency = calculate_player_production_consistency(reversed(rows), reversed(contexts))
    shares = calculate_player_pregame_usage_share(rows, contexts, totals)
    assert len(populations) == 3
    assert populations[0] == populations[1] == populations[2]
    assert [[r["game_id"] for r in windows["l3"]] for _, windows in populations[0]] == [
        [3, 4, 6],
        [4, 5, 6],
        [70],
    ]
    assert [[r["game_id"] for r in windows["l5"]] for _, windows in populations[0]] == [
        [1, 2, 3, 4, 6],
        [2, 3, 4, 5, 6],
        [70],
    ]
    assert [[r["game_id"] for r in windows["season"]] for _, windows in populations[0]] == [
        [1, 2, 3, 4, 6],
        [1, 2, 3, 4, 5, 6],
        [70],
    ]
    assert [r["l3_paired_games"] for r in shares] == [2, 1, 1]
    assert shares[0]["l3_target_share"] == 7 / 40
    assert shares[1]["l3_target_share"] == 4 / 20
    for left, middle, right in zip(average, consistency, shares, strict=True):
        for name in ROLLING_FIELDS[:9]:
            if name != "feature_version":
                assert left[name] == middle[name] == right[name]
        for window in WINDOW_SIZES:
            assert left[f"{window}_games"] == middle[f"{window}_games"] == right[f"{window}_games"]
    keys = [(r["game_id"], r["player_id"], r["information_cutoff_at"]) for r in shares]
    assert len(set(keys)) == 3


@pytest.mark.parametrize("field", ["completed_at", "available_at"])
def test_player_clock_at_cutoff_is_excluded_by_shared_selector(field):
    cutoff = target()["information_cutoff_at"]
    row = history_row(available_at=cutoff)
    row[field] = cutoff
    assert rolling([row], [team_row()])["season_games"] == 0


@pytest.mark.parametrize("mode", ["game", "pregame"])
def test_player_source_validation_and_duplicate_grain_remain_pa01(mode):
    with pytest.raises(ValueError, match="targets"):
        run(mode, [history_row(targets=True)], [team_row()])
    with pytest.raises(ValueError, match="Duplicate player-game"):
        run(mode, [history_row(), history_row(team_id=9)], [team_row()])


def test_duplicate_contexts_cannot_collide_silently():
    context = target()
    other = dict(
        context,
        information_cutoff_at=context["information_cutoff_at"].astimezone(
            timezone(timedelta(hours=2))
        ),
    )
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_player_pregame_usage_share([], [context, other], [])


def test_utc_normalization_and_source_text_normalization():
    total = team_row(denominator_source="  synthetic-v1  ")
    total["available_at"] = total["available_at"].astimezone(timezone(timedelta(hours=-5)))
    actual = calculate_player_game_usage_share([history_row()], [total])[0]
    assert actual["denominator_available_at"].tzinfo is UTC
    assert actual["denominator_available_at"] == team_row()["available_at"]
    assert actual["denominator_source"] == "synthetic-v1"


def test_deterministic_ordering_and_immutable_inputs_for_both_apis():
    rows = [
        history_row(i, player_id=player, targets=i, metadata={"notes": ["synthetic"]})
        for player in (8, 9)
        for i in range(1, 5)
    ]
    totals = [team_row(i, metadata={"notes": ["caller assertion"]}) for i in range(1, 5)]
    contexts = [target(player_id=player) for player in (8, 9)]
    before = deepcopy((rows, totals, contexts))
    game = calculate_player_game_usage_share([MappingProxyType(r) for r in rows], totals)
    expected = calculate_player_pregame_usage_share(
        rows, [MappingProxyType(r) for r in contexts], [MappingProxyType(r) for r in totals]
    )
    assert (rows, totals, contexts) == before
    random = Random(42)
    for _ in range(3):
        shuffled_rows, shuffled_totals, shuffled_contexts = deepcopy(before)
        random.shuffle(shuffled_rows)
        random.shuffle(shuffled_totals)
        random.shuffle(shuffled_contexts)
        assert calculate_player_game_usage_share(iter(shuffled_rows), iter(shuffled_totals)) == game
        assert (
            calculate_player_pregame_usage_share(
                iter(shuffled_rows), iter(shuffled_contexts), iter(shuffled_totals)
            )
            == expected
        )
    actual = rolling(rows, totals)
    actual["l3_target_share"] = 999
    assert calculate_player_pregame_usage_share(rows, contexts, totals) == expected
    with pytest.raises(ValueError, match="coverage_complete"):
        rolling(rows, [*totals, team_row(10, coverage_complete=False)])
    assert (rows, totals, contexts) == before


@pytest.mark.parametrize("bad", [None, {}, "rows", b"rows", 1])
def test_invalid_team_batch_types(bad):
    with pytest.raises(ValueError, match="iterable"):
        rolling([], bad)


@pytest.mark.parametrize("bad", [None, [], "row", 1])
def test_invalid_team_row_types(bad):
    with pytest.raises(ValueError, match="mapping"):
        rolling([], [bad])


def test_empty_batches_and_unused_totals_are_still_validated():
    assert calculate_player_game_usage_share([], []) == []
    assert calculate_player_pregame_usage_share([], [], []) == []
    with pytest.raises(ValueError, match="coverage_complete"):
        calculate_player_pregame_usage_share([], [], [team_row(coverage_complete=False)])
