"""Synthetic descriptive statistics and controls over the shared PA-02 population."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from math import sqrt
from random import Random
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.player_game_usage.definitions import PLAYER_GAME_USAGE_VERSION
from nfl_quant.features.player_pregame_rolling import selection
from nfl_quant.features.player_pregame_rolling.calculator import calculate_player_pregame_rolling
from nfl_quant.features.player_pregame_rolling.definitions import (
    AVERAGE_METRICS,
    CONTEXT_FIELDS,
    HISTORY_FIELDS,
    WINDOW_SIZES,
)
from nfl_quant.features.player_pregame_rolling.definitions import FEATURE_FIELDS as ROLLING_FIELDS
from nfl_quant.features.player_production_consistency.calculator import (
    calculate_player_production_consistency,
)
from nfl_quant.features.player_production_consistency.definitions import (
    CONSISTENCY_METRICS,
    FEATURE_FIELDS,
    METADATA_FIELDS,
    PLAYER_PRODUCTION_CONSISTENCY_VERSION,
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
    return calculate_player_production_consistency(history, [target(**changes)])[0]


def assert_metrics(actual, window, statistic, expected):
    assert len(expected) == len(CONSISTENCY_METRICS)
    for metric, value in zip(CONSISTENCY_METRICS, expected, strict=True):
        key = f"{window}_{metric}_{statistic}"
        if value is None:
            assert actual[key] is None
        else:
            assert actual[key] == pytest.approx(value)


@pytest.mark.parametrize(
    "statistic, source",
    [
        ("targets", "targets"),
        ("receptions", "receptions"),
        ("carries", "carries"),
        ("opportunities", "targets"),
        ("touches", "receptions"),
        ("receiving_yards", "receiving_yards"),
        ("rushing_yards", "rushing_yards"),
        ("scrimmage_yards", "receiving_yards"),
        ("receiving_tds", "receiving_tds"),
        ("rushing_tds", "rushing_tds"),
        ("scrimmage_touchdowns", "receiving_tds"),
    ],
)
def test_all_eleven_metrics_for_every_statistical_variable(statistic, source):
    rows = [history_row(i, **{source: value}) for i, value in enumerate([0, 2, 4, 6], 1)]
    actual = calculate(rows)
    assert actual["l3_games"] == 3
    assert_metrics(
        actual, "l3", statistic, (4, 2, 6, 8 / 3, sqrt(8 / 3), 3, 5, 2, 2, 0, sqrt(8 / 3) / 4)
    )
    for window in ("l5", "season"):
        assert actual[f"{window}_games"] == 4
        assert_metrics(
            actual, window, statistic, (3, 0, 6, 5, sqrt(5), 1.5, 4.5, 3, 2, 0.25, sqrt(5) / 3)
        )


def test_exact_l5_overfilled_l3_and_season_use_different_observations():
    rows = [history_row(i, targets=value) for i, value in enumerate([0, 0, 0, 2, 4, 6, 8], 1)]
    actual = calculate(rows)
    assert [actual[f"{w}_games"] for w in WINDOW_SIZES] == [3, 5, 7]
    assert [actual[f"{w}_median_targets"] for w in WINDOW_SIZES] == [6, 4, 2]
    assert actual["l3_variance_targets"] == pytest.approx(8 / 3)
    assert actual["l5_variance_targets"] == 8
    assert actual["season_variance_targets"] == pytest.approx(440 / 49)


def test_complete_output_schema_is_375_unique_fields_without_pa02_aggregates():
    actual = calculate([history_row()])
    assert tuple(actual) == FEATURE_FIELDS
    assert len(actual) == len(set(FEATURE_FIELDS)) == 375
    assert METADATA_FIELDS == ROLLING_FIELDS[:9]
    analytic = set(actual) - set(METADATA_FIELDS) - {f"{w}_games" for w in WINDOW_SIZES}
    assert analytic == {
        f"{w}_{m}_{s}" for w in WINDOW_SIZES for m in CONSISTENCY_METRICS for s in AVERAGE_METRICS
    }
    assert len(analytic) == 363
    assert not analytic.intersection(ROLLING_FIELDS[9:])
    assert actual["feature_version"] == PLAYER_PRODUCTION_CONSISTENCY_VERSION
    assert actual["source_feature_version"] == PLAYER_GAME_USAGE_VERSION


def test_empty_windows_have_zero_counts_and_no_defined_consistency_metrics():
    actual = calculate([])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 0
        for metric in CONSISTENCY_METRICS:
            assert all(actual[f"{window}_{metric}_{s}"] is None for s in AVERAGE_METRICS)


@pytest.mark.parametrize("value", [-4, 0, 5])
def test_single_observation_semantics(value):
    actual = calculate([history_row(receiving_yards=value)])
    for window in WINDOW_SIZES:
        assert actual[f"{window}_games"] == 1
        assert_metrics(
            actual,
            window,
            "receiving_yards",
            (
                value,
                value,
                value,
                0,
                0,
                value,
                value,
                0,
                0,
                float(value == 0),
                0 if value > 0 else None,
            ),
        )


@pytest.mark.parametrize("value", [-5, 0, 7])
def test_constant_and_all_zero_distributions(value):
    actual = calculate([history_row(i, rushing_yards=value) for i in range(1, 6)])
    for window in WINDOW_SIZES:
        assert_metrics(
            actual,
            window,
            "rushing_yards",
            (
                value,
                value,
                value,
                0,
                0,
                value,
                value,
                0,
                0,
                float(value == 0),
                0 if value > 0 else None,
            ),
        )


@pytest.mark.parametrize(
    "values, cv",
    [
        ([-1, 3], None),
        ([-4, -2], None),
        ([-2, 2], None),
        ([0, 0], None),
        ([0, 2], 1),
        ([2, 4], 1 / 3),
        ([-1, 5], None),
    ],
)
def test_cv_requires_all_nonnegative_observations_and_positive_mean(values, cv):
    actual = calculate([history_row(i, receiving_yards=value) for i, value in enumerate(values, 1)])
    for window in WINDOW_SIZES:
        key = f"{window}_cv_receiving_yards"
        if cv is None:
            assert actual[key] is None
        else:
            assert actual[key] == pytest.approx(cv)
    assert actual["season_min_receiving_yards"] == min(values)
    assert actual["season_max_receiving_yards"] == max(values)


@pytest.mark.parametrize(
    "values, expected",
    [
        ([1, 9], (5, 1, 9, 16, 4, 3, 7, 4, 4, 0, 0.8)),
        ([1, 2, 9], (2, 1, 9, 38 / 3, sqrt(38 / 3), 1.5, 5.5, 4, 1, 0, sqrt(38 / 3) / 4)),
    ],
)
def test_odd_even_interpolation_population_variance_and_unscaled_mad(values, expected):
    actual = calculate([history_row(i, targets=value) for i, value in enumerate(values, 1)])
    for window in WINDOW_SIZES:
        assert_metrics(actual, window, "targets", expected)


def test_even_nonuniform_quartiles_are_linearly_interpolated():
    actual = calculate([history_row(i, targets=value) for i, value in enumerate([0, 1, 3, 10], 1)])
    assert_metrics(
        actual,
        "season",
        "targets",
        (2, 0, 10, 15.25, sqrt(15.25), 0.75, 4.75, 4, 1.5, 0.25, sqrt(15.25) / 3.5),
    )


def test_extreme_valid_yardage_and_derived_counts_do_not_overflow():
    maximum = 2**31 - 1
    actual = calculate(
        [
            history_row(1, receiving_yards=-(2**31)),
            history_row(2, receiving_yards=maximum, targets=maximum, carries=maximum),
        ]
    )
    assert_metrics(
        actual,
        "season",
        "receiving_yards",
        (
            -0.5,
            -(2**31),
            maximum,
            (2**32 - 1) ** 2 / 4,
            (2**32 - 1) / 2,
            -1073741824.25,
            1073741823.25,
            (2**32 - 1) / 2,
            (2**32 - 1) / 2,
            0,
            None,
        ),
    )
    assert actual["season_max_opportunities"] == 2 * maximum
    assert actual["season_stddev_opportunities"] == maximum
    assert actual["season_cv_opportunities"] == 1


def test_zero_rows_count_and_lateral_production_does_not_create_missing_observations():
    rows = [history_row(1), history_row(4, receiving_yards=12, receiving_tds=1)]
    actual = calculate(rows)
    assert actual["season_games"] == 2
    assert actual["season_zero_rate_targets"] == 1
    assert actual["season_zero_rate_scrimmage_yards"] == 0.5
    assert actual["season_median_scrimmage_yards"] == 6
    assert actual["season_max_scrimmage_touchdowns"] == 1
    above_one = calculate([history_row(targets=1, receptions=2)])
    assert above_one["l3_median_receptions"] == 2


def test_both_calculators_consume_identical_actual_observations(monkeypatch):
    rows = [history_row(i, targets=i, team_id=1 if i == 3 else 2) for i in range(1, 8)]
    rows[4]["available_at"] = BASE + timedelta(days=7)
    rows[5]["available_at"] = BASE + timedelta(days=8)
    rows += [
        dict(history_row(1, targets=999), game_id=100),
        dict(history_row(2, targets=998), game_id=31, season_phase="preseason"),
        dict(history_row(2, targets=997), game_id=32, season_phase="postseason"),
        dict(history_row(2, targets=996), game_id=33, season=2025),
        dict(history_row(2, targets=50), game_id=80, player_id=9),
        dict(history_row(21, targets=995), game_id=81),
    ]
    contexts = [
        target(information_cutoff_at=BASE + timedelta(days=7)),
        target(information_cutoff_at=BASE + timedelta(days=8)),
        target(player_id=9),
    ]
    original = selection.select_player_pregame_windows
    populations = []

    def observe(history, contexts):
        selected = original(history, contexts)
        populations.append(deepcopy(selected))
        return selected

    monkeypatch.setattr(selection, "select_player_pregame_windows", observe)
    rolling = calculate_player_pregame_rolling(reversed(rows), reversed(contexts))
    consistency = calculate_player_production_consistency(rows, contexts)
    assert len(populations) == 2
    assert populations[0] == populations[1]
    expected = {
        "l3": [[2, 3, 4], [4, 5, 7], [80]],
        "l5": [[1, 2, 3, 4], [2, 3, 4, 5, 7], [80]],
        "season": [[1, 2, 3, 4], [1, 2, 3, 4, 5, 7], [80]],
    }
    for window, identities in expected.items():
        assert [
            [r["game_id"] for r in windows[window]] for _, windows in populations[0]
        ] == identities
    assert populations[0][0][1]["l3"][1]["team_id"] == 1
    for left, right in zip(rolling, consistency, strict=True):
        assert {k: left[k] for k in METADATA_FIELDS if k != "feature_version"} == {
            k: right[k] for k in METADATA_FIELDS if k != "feature_version"
        }
        for window in WINDOW_SIZES:
            assert left[f"{window}_games"] == right[f"{window}_games"]
    assert rolling[1]["l5_avg_targets"] == 21 / 5
    assert consistency[1]["l5_median_targets"] == 4
    assert consistency[0]["l3_median_targets"] == 3
    keys = [(r["game_id"], r["player_id"], r["information_cutoff_at"]) for r in consistency]
    assert len(set(keys)) == len(keys) == 3


@pytest.mark.parametrize("field", ["completed_at", "available_at"])
@pytest.mark.parametrize("offset", [timedelta(0), timedelta(microseconds=1)])
def test_equal_or_later_cutoff_clocks_are_excluded(field, offset):
    cutoff = target()["information_cutoff_at"]
    row = history_row(available_at=cutoff + offset)
    row[field] = cutoff + offset
    assert calculate([row])["season_games"] == 0


def test_strictly_earlier_clocks_are_eligible_and_cutoff_can_equal_target_kickoff():
    kickoff = target()["kickoff_at"]
    before = kickoff - timedelta(microseconds=1)
    row = history_row(completed_at=before, available_at=before)
    assert calculate([row], information_cutoff_at=kickoff)["l3_games"] == 1
    with pytest.raises(ValueError, match="information_cutoff_at"):
        calculate([], information_cutoff_at=kickoff + timedelta(microseconds=1))


@pytest.mark.parametrize("phase", ["preseason", "postseason"])
def test_nonregular_contexts_have_empty_windows(phase):
    actual = calculate([history_row()], season_phase=phase)
    assert actual["season_games"] == 0
    assert actual["season_median_targets"] is None


@pytest.mark.parametrize("field", ["kickoff_at", "completed_at", "available_at"])
@pytest.mark.parametrize("bad", [None, datetime(2026, 9, 1), "2026-09-01"])
def test_malformed_history_clocks_are_rejected_even_when_ineligible(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([history_row(player_id=99, **{field: bad})])


@pytest.mark.parametrize(
    "changes",
    [
        {"completed_at": BASE + timedelta(days=1)},
        {"available_at": BASE + timedelta(days=1, hours=2)},
    ],
)
def test_invalid_historical_clock_order_is_rejected(changes):
    with pytest.raises(ValueError, match="kickoff_at < completed_at <= available_at"):
        calculate([history_row(**changes)])


@pytest.mark.parametrize("field", ["kickoff_at", "information_cutoff_at"])
def test_naive_context_clocks_are_rejected(field):
    with pytest.raises(ValueError, match=field):
        calculate([], **{field: datetime(2026, 9, 1)})


@pytest.mark.parametrize("field", HISTORY_FIELDS)
def test_missing_history_fields_are_rejected(field):
    row = history_row()
    del row[field]
    with pytest.raises(ValueError, match=field):
        calculate([row])


@pytest.mark.parametrize("field", CONTEXT_FIELDS)
def test_missing_context_fields_are_rejected(field):
    context = target()
    del context[field]
    with pytest.raises(ValueError, match=field):
        calculate_player_production_consistency([], [context])


@pytest.mark.parametrize(
    "field, bad",
    [
        ("targets", True),
        ("receptions", np.bool_(False)),
        ("carries", 1.0),
        ("receiving_yards", None),
        ("rushing_tds", -1),
        ("receiving_tds", 2**31),
        ("player_id", 0),
        ("team_id", "2"),
        ("season", True),
        ("season_phase", "REG"),
    ],
)
def test_source_validation_remains_strict(field, bad):
    with pytest.raises(ValueError, match=field):
        calculate([history_row(**{field: bad})])


@pytest.mark.parametrize(
    "changes", [{}, {"team_id": 9}, {"available_at": BASE + timedelta(days=10)}]
)
def test_duplicate_history_is_rejected(changes):
    row = history_row()
    with pytest.raises(ValueError, match="Duplicate player-game"):
        calculate([row, dict(row, **changes)])


@pytest.mark.parametrize("changes", [{}, {"team_id": 2}, {"season": 2025}])
def test_duplicate_contexts_are_rejected(changes):
    context = target()
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_player_production_consistency([], [context, dict(context, **changes)])


def test_utc_normalization_and_equivalent_context_duplicate_detection():
    rows = [history_row(targets=3)]
    expected = calculate(rows)
    local = timezone(timedelta(hours=-5))
    for name in ("kickoff_at", "completed_at", "available_at"):
        rows[0][name] = rows[0][name].astimezone(local)
    context = target()
    for name in ("kickoff_at", "information_cutoff_at"):
        context[name] = context[name].astimezone(local)
    assert calculate_player_production_consistency(rows, [context]) == [expected]
    assert expected["target_kickoff_at"].tzinfo is UTC
    with pytest.raises(ValueError, match="Duplicate prediction-context"):
        calculate_player_production_consistency([], [context, target()])


@pytest.mark.parametrize("ties, expected_median", [(False, 3), (True, 2)])
def test_selection_order_and_ties_are_deterministic(ties, expected_median):
    rows = [dict(history_row(i, targets=i), game_id=20 - i) for i in range(1, 5)]
    if ties:
        for row in rows:
            row["kickoff_at"] = BASE + timedelta(days=1)
    contexts = [target(player_id=9), target(), target(game_id=101)]
    expected = calculate_player_production_consistency(rows, contexts)
    assert expected[0]["l3_median_targets"] == expected_median
    random = Random(42)
    for _ in range(3):
        random.shuffle(rows)
        random.shuffle(contexts)
        assert calculate_player_production_consistency(iter(rows), iter(contexts)) == expected


def test_input_preservation_and_fresh_outputs():
    row = history_row(targets=np.int64(3), opportunities=999, metadata={"notes": ["synthetic"]})
    context = target()
    before = deepcopy((row, context))
    expected = calculate_player_production_consistency(
        [MappingProxyType(row)], [MappingProxyType(context)]
    )
    assert expected[0]["l3_median_opportunities"] == 3
    assert (row, context) == before
    actual = calculate_player_production_consistency([row], [context])
    actual[0]["l3_median_targets"] = 999
    assert calculate_player_production_consistency([row], [context]) == expected
    assert (row, context) == before
    with pytest.raises(ValueError, match="targets"):
        calculate_player_production_consistency([row, history_row(2, targets=None)], [context])
    assert (row, context) == before


@pytest.mark.parametrize("field", ["history", "contexts"])
@pytest.mark.parametrize("bad", [None, {}, "row"])
def test_invalid_batch_types(field, bad):
    args = dict(history=[], contexts=[])
    args[field] = bad
    with pytest.raises(ValueError, match="iterable"):
        calculate_player_production_consistency(**args)


@pytest.mark.parametrize("field", ["history", "contexts"])
def test_invalid_row_types(field):
    args = dict(history=[], contexts=[])
    args[field] = [None]
    with pytest.raises(ValueError, match="mapping"):
        calculate_player_production_consistency(**args)


def test_no_contexts_still_validates_history():
    assert calculate_player_production_consistency([history_row()], []) == []
    with pytest.raises(ValueError, match="available_at"):
        calculate_player_production_consistency([history_row(available_at=None)], [])
