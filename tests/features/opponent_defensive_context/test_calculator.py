"""Synthetic opponent schedules, independent coverage and weighted defensive totals."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta, timezone
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.opponent_defensive_context.calculator import (
    calculate_opponent_defensive_context,
)
from nfl_quant.features.opponent_defensive_context.definitions import (
    COLLECTIVE_COUNT_FIELDS,
    COLLECTIVE_FIELDS,
    COLLECTIVE_METRICS,
    FEATURE_FIELDS,
    GAME_FIELDS,
    METADATA_FIELDS,
    OPPONENT_DEFENSIVE_CONTEXT_VERSION,
    POSITIONAL_AVERAGES,
    POSITIONAL_FIELDS,
    POSITIONAL_RATIOS,
    PREDICTION_CONTEXT_FIELDS,
)
from nfl_quant.features.player_game_usage.definitions import STAT_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import WINDOW_SIZES
from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.features.team_game_pregame_pbp.definitions import RATIO_METRICS as PBP_RATIOS

BASE = datetime(2026, 9, 1, tzinfo=UTC)


def game(game_id=1, **changes):
    kickoff = BASE + timedelta(days=game_id)
    return (
        dict(
            game_id=game_id,
            home_team_id=2,
            away_team_id=3,
            season=2026,
            season_phase="regular",
            kickoff_at=kickoff,
            completed_at=kickoff + timedelta(hours=3),
            available_at=kickoff + timedelta(hours=4),
        )
        | changes
    )


def collective(game_id=1, **changes):
    return (
        dict(
            game_id=game_id,
            team_id=2,
            opponent_team_id=3,
            feature_version=TEAM_GAME_PBP_FEATURE_VERSION,
            available_at=BASE + timedelta(days=game_id, hours=5),
            source="synthetic-pbp",
            coverage_complete=True,
            defense_plays=10,
            defense_epa_allowed_total=-2,
            defense_successes_allowed=4,
            defense_explosive_plays_allowed=2,
            defense_dropbacks_faced=6,
            defense_designed_rushes_faced=4,
            neutral_dropbacks_faced=3,
            neutral_designed_rushes_faced=1,
            defense_drives_faced=2,
        )
        | changes
    )


def positional(game_id=1, **changes):
    return (
        dict(
            game_id=game_id,
            team_id=2,
            opponent_team_id=3,
            position_group="WR",
            targets=4,
            receptions=3,
            receiving_yards=30,
            receiving_tds=1,
            carries=2,
            rushing_yards=6,
            rushing_tds=0,
            available_at=BASE + timedelta(days=game_id, hours=6),
            source="synthetic-position",
            coverage_complete=True,
        )
        | changes
    )


def context(**changes):
    kickoff = BASE + timedelta(days=20)
    return (
        dict(
            game_id=100,
            player_id=8,
            team_id=9,
            opponent_team_id=2,
            season=2026,
            season_phase="regular",
            position_group="WR",
            kickoff_at=kickoff,
            information_cutoff_at=kickoff - timedelta(hours=1),
            position_available_at=BASE,
        )
        | changes
    )


def calculate(games=None, teams=None, positions=None, **changes):
    return calculate_opponent_defensive_context(
        [game()] if games is None else games,
        [collective()] if teams is None else teams,
        [positional()] if positions is None else positions,
        [context(**changes)],
    )[0]


def assert_values(actual, window, names, expected):
    for name, value in zip(names, expected, strict=True):
        assert actual[f"{window}_{name}"] == pytest.approx(value)


def test_all_twenty_one_metrics_have_hand_calculated_weighted_values():
    teams = [
        collective(),
        collective(
            2,
            defense_plays=30,
            defense_epa_allowed_total=8,
            defense_successes_allowed=3,
            defense_explosive_plays_allowed=1,
            defense_dropbacks_faced=10,
            defense_designed_rushes_faced=20,
            neutral_dropbacks_faced=1,
            neutral_designed_rushes_faced=9,
            defense_drives_faced=3,
        ),
    ]
    positions = [
        positional(),
        positional(
            2,
            targets=2,
            receptions=1,
            receiving_yards=-4,
            receiving_tds=0,
            carries=1,
            rushing_yards=-2,
            rushing_tds=1,
        ),
    ]
    actual = calculate([game(), game(2)], teams, positions)
    for window in WINDOW_SIZES:
        assert (
            actual[f"{window}_games"]
            == actual[f"{window}_collective_games"]
            == actual[f"{window}_positional_games"]
            == 2
        )
        assert_values(
            actual,
            window,
            COLLECTIVE_METRICS,
            (6 / 40, 7 / 40, 3 / 40, 16 / 40, 4 / 14, 40 / 5, 20, 2.5, 8, 12),
        )
        assert_values(
            actual,
            window,
            (*POSITIONAL_AVERAGES, *POSITIONAL_RATIOS),
            (3, 2, 13, 0.5, 1.5, 2, 0.5, 4 / 6, 26 / 6, 26 / 4, 4 / 3),
        )
    assert actual["season_defense_epa_allowed_per_play"] != pytest.approx((-2 / 10 + 8 / 30) / 2)
    assert actual["season_catch_rate_allowed"] != pytest.approx((3 / 4 + 1 / 2) / 2)


def test_reused_defensive_formulas_and_complete_84_field_schema():
    actual = calculate()
    assert tuple(actual) == FEATURE_FIELDS
    assert len(actual) == len(set(FEATURE_FIELDS)) == 84
    assert len(METADATA_FIELDS) == 12
    assert len(COLLECTIVE_METRICS) == 10
    assert len(POSITIONAL_AVERAGES) + len(POSITIONAL_RATIOS) == 11
    for name in list(COLLECTIVE_METRICS)[:8]:
        assert COLLECTIVE_METRICS[name] is PBP_RATIOS[name]
    assert actual["feature_version"] == OPPONENT_DEFENSIVE_CONTEXT_VERSION
    assert actual["source_feature_version"] == TEAM_GAME_PBP_FEATURE_VERSION
    assert not any("offense_" in name or "passing" in name for name in actual)
    assert not any("offense_" in name for name in COLLECTIVE_FIELDS)


@pytest.mark.parametrize("count", [1, 2, 3, 5, 7])
def test_latest_same_season_windows_are_partial_exact_and_overfilled(count):
    actual = calculate(
        [game(i) for i in range(1, count + 1)],
        [collective(i) for i in range(1, count + 1)],
        [positional(i, targets=i) for i in range(1, count + 1)],
    )
    for window, limit in WINDOW_SIZES.items():
        size = count if limit is None else min(limit, count)
        assert actual[f"{window}_games"] == size
        assert actual[f"{window}_collective_games"] == size
        assert actual[f"{window}_positional_games"] == size
        assert actual[f"{window}_avg_targets_allowed"] == count - (size - 1) / 2


def test_underlying_schedule_and_independent_coverage_do_not_extend_windows():
    actual = calculate(
        [game(i) for i in range(1, 8)],
        [collective(1, defense_epa_allowed_total=100), collective(5, defense_epa_allowed_total=10)],
        [positional(2, targets=2), positional(6, targets=6)],
    )
    assert [actual[f"{w}_games"] for w in WINDOW_SIZES] == [3, 5, 7]
    assert [actual[f"{w}_collective_games"] for w in WINDOW_SIZES] == [1, 1, 2]
    assert [actual[f"{w}_positional_games"] for w in WINDOW_SIZES] == [1, 1, 2]
    assert actual["l3_defense_epa_allowed_per_play"] == 1
    assert actual["l3_avg_targets_allowed"] == 6
    assert actual["season_avg_targets_allowed"] == 4


def test_missing_populations_and_empty_windows_are_undefined():
    for actual in (calculate([], [], []), calculate(teams=[], positions=[])):
        for window in WINDOW_SIZES:
            assert actual[f"{window}_collective_games"] == actual[f"{window}_positional_games"] == 0
            assert all(
                actual[f"{window}_{metric}"] is None
                for metric in (*COLLECTIVE_METRICS, *POSITIONAL_AVERAGES, *POSITIONAL_RATIOS)
            )
    assert calculate(teams=[], positions=[])["season_games"] == 1
    assert calculate([], [], [])["season_games"] == 0


def test_complete_zero_observations_retain_coverage_and_null_epa_semantics():
    team = collective(**dict.fromkeys(COLLECTIVE_COUNT_FIELDS, 0), defense_epa_allowed_total=None)
    pos = positional(**dict.fromkeys(STAT_FIELDS, 0))
    actual = calculate(teams=[team], positions=[pos])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_collective_games"] == actual[f"{window}_positional_games"] == 1
        for name in (
            "defense_plays_per_game",
            "defense_drives_faced_per_game",
            "defense_dropbacks_faced_per_game",
            "defense_designed_rushes_faced_per_game",
        ):
            assert actual[f"{window}_{name}"] == 0
        assert actual[f"{window}_defense_epa_allowed_per_play"] is None
        assert actual[f"{window}_defense_plays_per_drive_allowed"] is None
        assert all(actual[f"{window}_{name}"] == 0 for name in POSITIONAL_AVERAGES)
        assert all(actual[f"{window}_{name}"] is None for name in POSITIONAL_RATIOS)


def test_multiple_opponents_and_both_home_away_defensive_perspectives():
    games = [game(), game(2, home_team_id=4, away_team_id=5)]
    teams = [
        collective(),
        collective(team_id=3, opponent_team_id=2, defense_epa_allowed_total=5),
        collective(2, team_id=4, opponent_team_id=5),
    ]
    positions = [
        positional(),
        positional(team_id=3, opponent_team_id=2, targets=8),
        positional(2, team_id=4, opponent_team_id=5, targets=12),
    ]
    contexts = [
        context(),
        context(player_id=9, opponent_team_id=3),
        context(player_id=10, opponent_team_id=4),
    ]
    result = calculate_opponent_defensive_context(games, teams, positions, reversed(contexts))
    assert [r["season_avg_targets_allowed"] for r in result] == [4, 8, 12]
    assert [r["season_defense_epa_allowed_per_play"] for r in result] == [-0.2, 0.5, -0.2]
    assert all(r["season_games"] == 1 for r in result)
    # No player-game history is an input: new player identities retain opponent context.
    assert calculate(player_id=999)["season_games"] == 1


@pytest.mark.parametrize("position", ["WR", "TE", "RB", "FB", "QB"])
def test_known_position_groups_are_isolated_and_qb_passing_is_not_calculated(position):
    positions = [
        positional(position_group=p, targets=index, passing_yards=999)
        for index, p in enumerate(("WR", "TE", "RB", "FB", "QB"), 1)
    ]
    actual = calculate(positions=positions, position_group=position)
    assert actual["season_positional_games"] == 1
    assert (
        actual["season_avg_targets_allowed"] == ("WR", "TE", "RB", "FB", "QB").index(position) + 1
    )
    assert not any("passing" in key for key in actual)


def test_unknown_preserves_collective_but_never_uses_positional_sources():
    actual = calculate(
        positions=[positional(), positional(position_group="UNKNOWN")],
        position_group="UNKNOWN",
        position_available_at=None,
    )
    assert actual["season_collective_games"] == actual["season_games"] == 1
    assert actual["season_positional_games"] == 0
    assert all(
        actual[f"season_{name}"] is None for name in (*POSITIONAL_AVERAGES, *POSITIONAL_RATIOS)
    )
    with pytest.raises(ValueError, match="UNKNOWN"):
        calculate(position_group="UNKNOWN")


@pytest.mark.parametrize(
    "bad",
    [
        None,
        True,
        "2026-09-01",
        datetime(2026, 9, 1),
        BASE + timedelta(days=20),
        BASE + timedelta(days=19, hours=23),
    ],
)
def test_missing_naive_or_late_known_position_availability_is_rejected(bad):
    with pytest.raises(ValueError, match="position_available_at"):
        calculate(position_available_at=bad)


def test_position_available_just_before_cutoff_is_accepted():
    actual = calculate(
        position_available_at=context()["information_cutoff_at"] - timedelta(microseconds=1)
    )
    assert actual["season_positional_games"] == 1


@pytest.mark.parametrize("phase", ["preseason", "postseason"])
def test_same_season_regular_population_only(phase):
    games = [game(1), game(2, season=2025), game(3, season_phase=phase)]
    assert calculate(games, [], [])["season_games"] == 1
    assert calculate(games, [], [], season_phase=phase)["season_games"] == 0


def test_target_game_and_future_kickoffs_are_excluded():
    games = [dict(game(), game_id=100), game(20), game(21), game(2)]
    assert calculate(games, [], [])["season_games"] == 1


@pytest.mark.parametrize("field", ["completed_at", "available_at"])
@pytest.mark.parametrize("offset", [timedelta(0), timedelta(microseconds=1)])
def test_game_completion_and_metadata_availability_at_cutoff_are_excluded(field, offset):
    cutoff = context()["information_cutoff_at"]
    historical = game(available_at=cutoff + offset)
    historical[field] = cutoff + offset
    actual = calculate(
        [historical],
        [collective(available_at=cutoff + offset)],
        [positional(available_at=cutoff + offset)],
    )
    assert actual["season_games"] == 0


@pytest.mark.parametrize("which", ["collective", "positional"])
@pytest.mark.parametrize("offset", [timedelta(0), timedelta(microseconds=1)])
def test_source_at_or_after_cutoff_drops_only_its_own_coverage(which, offset):
    teams, positions = [collective()], [positional()]
    (teams if which == "collective" else positions)[0]["available_at"] = (
        context()["information_cutoff_at"] + offset
    )
    actual = calculate(teams=teams, positions=positions)
    assert actual["season_games"] == 1
    assert actual[f"season_{which}_games"] == 0
    assert actual[f"season_{'positional' if which == 'collective' else 'collective'}_games"] == 1


def test_earlier_source_versions_and_multiple_cutoffs_have_independent_coverage():
    teams = [collective(available_at=BASE + timedelta(days=8))]
    positions = [positional(available_at=BASE + timedelta(days=7))]
    contexts = [context(information_cutoff_at=BASE + timedelta(days=day)) for day in (7, 8, 9)]
    result = calculate_opponent_defensive_context([game()], teams, positions, reversed(contexts))
    assert [
        (r["season_games"], r["season_collective_games"], r["season_positional_games"])
        for r in result
    ] == [(1, 0, 0), (1, 0, 1), (1, 1, 1)]
    assert len({(r["game_id"], r["player_id"], r["information_cutoff_at"]) for r in result}) == 3


def test_source_availability_at_completion_is_valid_and_independent_of_metadata_clock():
    historical = game(available_at=BASE + timedelta(days=2))
    actual = calculate(
        [historical],
        [collective(available_at=historical["completed_at"])],
        [positional(available_at=historical["completed_at"])],
    )
    assert actual["season_collective_games"] == actual["season_positional_games"] == 1


@pytest.mark.parametrize("which", ["collective", "positional"])
def test_source_before_completion_is_rejected_even_with_no_contexts(which):
    teams, positions = [collective()], [positional()]
    (teams if which == "collective" else positions)[0]["available_at"] = game()[
        "completed_at"
    ] - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="available_at.*completed_at"):
        calculate_opponent_defensive_context([game()], teams, positions, [])


def test_valid_late_statistical_changes_do_not_affect_earlier_features_or_coverage():
    expected = calculate(teams=[], positions=[])
    for epa, yards in ((-100, -20), (100, 1000)):
        late = context()["kickoff_at"]
        actual = calculate(
            teams=[collective(available_at=late, defense_epa_allowed_total=epa)],
            positions=[positional(available_at=late, receiving_yards=yards)],
        )
        assert actual == expected


@pytest.mark.parametrize("which", ["collective", "positional"])
def test_malformed_or_contradictory_late_versions_fail_global_validation(which):
    late = context()["kickoff_at"]
    teams = (
        [collective(available_at=late, defense_successes_allowed=11)]
        if which == "collective"
        else []
    )
    positions = [positional(available_at=late, targets=None)] if which == "positional" else []
    with pytest.raises(ValueError):
        calculate_opponent_defensive_context([game()], teams, positions, [])
    with pytest.raises(ValueError):
        calculate(teams=teams, positions=positions)


@pytest.mark.parametrize("field", COLLECTIVE_COUNT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, np.bool_(False), 1.0, "1", -1, 2**63])
def test_strict_collective_counter_types_and_bounds(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate(teams=[collective(**{field: bad})])


@pytest.mark.parametrize("field", STAT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, np.bool_(True), 1.0, "1", 2**63])
def test_strict_positional_statistic_types_and_bounds(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate(positions=[positional(**{field: bad})])


@pytest.mark.parametrize(
    "bad", [True, np.bool_(True), "1", float("nan"), float("inf"), -float("inf")]
)
def test_epa_requires_finite_signed_real_values(bad):
    with pytest.raises(ValueError, match="EPA|epa"):
        calculate(teams=[collective(defense_epa_allowed_total=bad)])


def test_epa_null_rules_and_aggregate_overflow_fail_closed():
    with pytest.raises(ValueError, match="EPA"):
        calculate(teams=[collective(defense_epa_allowed_total=None)])
    zero = collective(**dict.fromkeys(COLLECTIVE_COUNT_FIELDS, 0), defense_epa_allowed_total=0.0)
    with pytest.raises(ValueError, match="EPA"):
        calculate(teams=[zero])
    with pytest.raises(ValueError, match="aggregate.*finite"):
        calculate(
            [game(), game(2)],
            [
                collective(defense_epa_allowed_total=1e308),
                collective(2, defense_epa_allowed_total=1e308),
            ],
            [],
        )
    assert (
        calculate(teams=[collective(defense_epa_allowed_total=np.float64(-5))])[
            "season_defense_epa_allowed_per_play"
        ]
        == -0.5
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"defense_successes_allowed": 11},
        {"defense_explosive_plays_allowed": 11},
        {"defense_dropbacks_faced": 11},
        {"defense_designed_rushes_faced": 11},
        {"defense_drives_faced": 11},
        {"neutral_dropbacks_faced": 7},
        {"neutral_designed_rushes_faced": 5},
    ],
)
def test_relevant_collective_count_consistency(changes):
    with pytest.raises(ValueError, match="exceeds"):
        calculate(teams=[collective(**changes)])


def test_signed_lateral_production_and_catch_rates_above_one_are_preserved():
    actual = calculate(
        positions=[
            positional(targets=1, receptions=2, receiving_yards=-4, carries=1, rushing_yards=-3)
        ]
    )
    assert actual["season_catch_rate_allowed"] == 2
    assert actual["season_yards_allowed_per_target"] == -4
    assert actual["season_yards_allowed_per_reception"] == -2
    assert actual["season_yards_allowed_per_carry"] == -3
    lateral = positional(**dict.fromkeys(STAT_FIELDS, 0))
    lateral.update(receiving_yards=17, receiving_tds=1)
    actual = calculate(positions=[lateral])
    assert actual["season_avg_receiving_yards_allowed"] == 17
    assert actual["season_avg_receiving_tds_allowed"] == 1
    assert all(actual[f"season_{metric}"] is None for metric in POSITIONAL_RATIOS)


def test_int64_aggregate_bounds_and_numpy_integer_normalization():
    position = positional(**{name: np.int64(2**63 - 1) for name in STAT_FIELDS})
    position["rushing_yards"] = np.int64(-(2**63))
    actual = calculate(positions=[position], player_id=np.int64(8))
    assert type(actual["player_id"]) is int
    assert actual["season_avg_targets_allowed"] == (2**63 - 1) / 1
    assert actual["season_yards_allowed_per_target"] == 1
    assert actual["season_yards_allowed_per_carry"] == -(2**63) / (2**63 - 1)


@pytest.mark.parametrize("which", ["collective", "positional"])
@pytest.mark.parametrize(
    "changes",
    [
        {"team_id": 4},
        {"opponent_team_id": 4},
        {"team_id": 3, "opponent_team_id": 3},
        {"game_id": 999},
    ],
)
def test_sources_require_known_game_and_correct_participant_attribution(which, changes):
    teams, positions = [collective()], [positional()]
    (teams if which == "collective" else positions)[0].update(changes)
    with pytest.raises(ValueError, match="attribution|metadata"):
        calculate(teams=teams, positions=positions)


@pytest.mark.parametrize("which", ["collective", "positional"])
@pytest.mark.parametrize("coverage", [False, None, 1, "True", np.bool_(True)])
def test_only_explicit_complete_source_coverage_is_accepted(which, coverage):
    teams, positions = [collective()], [positional()]
    (teams if which == "collective" else positions)[0]["coverage_complete"] = coverage
    with pytest.raises(ValueError, match="coverage_complete"):
        calculate(teams=teams, positions=positions)


@pytest.mark.parametrize("bad", [None, "", "  ", 1, True])
def test_source_identifier_is_nonblank_text(bad):
    with pytest.raises(ValueError, match="source"):
        calculate(teams=[collective(source=bad)])


def test_wrong_collective_feature_version_is_not_silently_skipped():
    with pytest.raises(ValueError, match="feature_version"):
        calculate(teams=[collective(feature_version="wrong", available_at=context()["kickoff_at"])])


@pytest.mark.parametrize("field", GAME_FIELDS)
def test_missing_game_fields_are_rejected(field):
    value = game()
    del value[field]
    with pytest.raises(ValueError, match=field):
        calculate([value])


@pytest.mark.parametrize("field", COLLECTIVE_FIELDS)
def test_missing_collective_fields_are_rejected_without_offensive_requirements(field):
    value = collective()
    del value[field]
    with pytest.raises(ValueError, match=field):
        calculate(teams=[value])


@pytest.mark.parametrize("field", POSITIONAL_FIELDS)
def test_missing_positional_fields_are_rejected(field):
    value = positional()
    del value[field]
    with pytest.raises(ValueError, match=field):
        calculate(positions=[value])


@pytest.mark.parametrize("field", PREDICTION_CONTEXT_FIELDS)
def test_missing_context_fields_are_rejected(field):
    value = context()
    del value[field]
    with pytest.raises(ValueError, match=field):
        calculate_opponent_defensive_context([], [], [], [value])


@pytest.mark.parametrize("field", ["game_id", "home_team_id", "away_team_id"])
@pytest.mark.parametrize("bad", [None, True, 1.0, "1", 0, 2**63])
def test_strict_game_id_domains(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([dict(game(), **{field: bad})])


@pytest.mark.parametrize("field", ["kickoff_at", "completed_at", "available_at"])
@pytest.mark.parametrize("bad", [None, datetime(2026, 9, 1), "2026-09-01", date(2026, 9, 1)])
def test_game_clocks_are_required_aware_datetimes(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([game(**{field: bad})])


@pytest.mark.parametrize(
    "changes",
    [
        {"home_team_id": 3},
        {"season": True},
        {"season_phase": "REG"},
        {"completed_at": BASE + timedelta(days=1)},
        {"available_at": BASE + timedelta(days=1, hours=2)},
    ],
)
def test_game_participants_seasons_and_clock_order_are_validated(changes):
    with pytest.raises(ValueError):
        calculate([game(**changes)])


@pytest.mark.parametrize(
    "changes",
    [
        {"team_id": 2},
        {"opponent_team_id": True},
        {"player_id": 0},
        {"season": 1919},
        {"season_phase": None},
        {"position_group": "wr"},
        {"information_cutoff_at": BASE + timedelta(days=21)},
    ],
)
def test_invalid_context_fields_are_rejected(changes):
    with pytest.raises(ValueError):
        calculate(**changes)


def test_duplicates_game_source_versions_and_context_grain_fail():
    with pytest.raises(ValueError, match="Duplicate historical game"):
        calculate([game(), game(available_at=BASE + timedelta(days=5))])
    with pytest.raises(ValueError, match="Duplicate collective"):
        calculate(teams=[collective(), collective(source="different")])
    with pytest.raises(ValueError, match="Duplicate positional"):
        calculate(positions=[positional(), positional(source="different")])
    first = context()
    second = dict(
        first,
        information_cutoff_at=first["information_cutoff_at"].astimezone(
            timezone(timedelta(hours=2))
        ),
    )
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_opponent_defensive_context([], [], [], [first, second])


def test_utc_normalization_and_timestamp_tie_break_use_game_id():
    games = [game(i, kickoff_at=BASE + timedelta(days=1)) for i in range(1, 5)]
    teams = [collective(i) for i in range(1, 5)]
    positions = [positional(i, targets=i) for i in range(1, 5)]
    expected = calculate(games, teams, positions)
    assert expected["l3_avg_targets_allowed"] == 3
    local = timezone(timedelta(hours=-5))
    for row in games:
        for field in ("kickoff_at", "completed_at", "available_at"):
            row[field] = row[field].astimezone(local)
    for row in (*teams, *positions):
        row["available_at"] = row["available_at"].astimezone(local)
    target = context()
    for field in ("kickoff_at", "information_cutoff_at", "position_available_at"):
        target[field] = target[field].astimezone(local)
    assert calculate_opponent_defensive_context(reversed(games), teams, positions, [target]) == [
        expected
    ]
    assert expected["target_kickoff_at"].tzinfo is UTC
    assert expected["position_available_at"].tzinfo is UTC


def test_kickoff_order_precedes_game_id_and_inputs_are_immutable_and_repeatable():
    games = [dict(game(i), game_id=20 - i, notes={"nested": ["synthetic"]}) for i in range(1, 5)]
    teams = [dict(collective(i), game_id=20 - i) for i in range(1, 5)]
    positions = [dict(positional(i, targets=i), game_id=20 - i) for i in range(1, 5)]
    targets = [context(player_id=9), context()]
    before = deepcopy((games, teams, positions, targets))
    expected = calculate_opponent_defensive_context(games, teams, positions, targets)
    assert expected[0]["l3_avg_targets_allowed"] == 3
    random = Random(42)
    for _ in range(3):
        batches = deepcopy(before)
        for batch in batches:
            random.shuffle(batch)
        actual = calculate_opponent_defensive_context(*(iter(batch) for batch in batches))
        assert actual == expected
    proxied = [[MappingProxyType(row) for row in batch] for batch in before]
    assert calculate_opponent_defensive_context(*proxied) == expected
    expected[0]["l3_avg_targets_allowed"] = 999
    assert calculate_opponent_defensive_context(*before)[0]["l3_avg_targets_allowed"] == 3
    assert (games, teams, positions, targets) == before
    with pytest.raises(ValueError, match="coverage_complete"):
        calculate_opponent_defensive_context(
            games, [*teams, dict(teams[0], coverage_complete=False)], positions, targets
        )
    assert (games, teams, positions, targets) == before


@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("bad", [None, {}, "row", 1])
def test_invalid_batch_types(index, bad):
    args = [[], [], [], []]
    args[index] = bad
    with pytest.raises(ValueError, match="iterable"):
        calculate_opponent_defensive_context(*args)


@pytest.mark.parametrize("index", range(4))
def test_invalid_row_types(index):
    args = [[], [], [], []]
    args[index] = [None]
    with pytest.raises(ValueError, match="mapping"):
        calculate_opponent_defensive_context(*args)


def test_empty_contexts_still_validate_sources_and_empty_inputs_return_empty_list():
    assert calculate_opponent_defensive_context([], [], [], []) == []
    with pytest.raises(ValueError, match="coverage_complete"):
        calculate_opponent_defensive_context(
            [game()], [collective(coverage_complete=False)], [], []
        )


@pytest.mark.parametrize(
    "field, bad",
    [
        ("targets", -1),
        ("receptions", -1),
        ("carries", -1),
        ("receiving_tds", -1),
        ("rushing_tds", -1),
        ("receiving_yards", -(2**63) - 1),
        ("rushing_yards", -(2**63) - 1),
    ],
)
def test_positional_count_and_signed_yardage_lower_bounds(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate(positions=[positional(**{field: bad})])


@pytest.mark.parametrize("which", ["collective", "positional"])
@pytest.mark.parametrize("bad", [None, datetime(2026, 9, 1), "2026-09-01"])
def test_source_availability_requires_aware_datetime(which, bad):
    teams, positions = [collective()], [positional()]
    (teams if which == "collective" else positions)[0]["available_at"] = bad
    with pytest.raises(ValueError, match="available_at"):
        calculate(teams=teams, positions=positions)
