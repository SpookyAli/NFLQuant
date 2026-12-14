"""Synthetic sports-stat examples; no database, ingestion or operational inputs."""

from copy import deepcopy
from types import MappingProxyType

import numpy as np
import pytest

from nfl_quant.features.player_game_usage.calculator import calculate_player_game_usage
from nfl_quant.features.player_game_usage.definitions import (
    FEATURE_FIELDS,
    IDENTITY_FIELDS,
    METRIC_FIELDS,
    PLAYER_GAME_USAGE_VERSION,
    REQUIRED_FIELDS,
    STAT_FIELDS,
)
from nfl_quant.ingestion.nflverse.player_stats_contract import STATS


@pytest.fixture
def row():
    return dict(
        game_id=100,
        player_id=8,
        team_id=2,
        targets=0,
        receptions=0,
        receiving_yards=0,
        receiving_tds=0,
        carries=0,
        rushing_yards=0,
        rushing_tds=0,
    )


@pytest.mark.parametrize(
    "changes, expected",
    [
        (
            dict(targets=5, receptions=3, receiving_yards=30, receiving_tds=1),
            (5, 3, 30, 1, 0.6, 6.0, 10.0, None, 10.0),
        ),
        (
            dict(carries=8, rushing_yards=40, rushing_tds=1),
            (8, 8, 40, 1, None, None, None, 5.0, 5.0),
        ),
        (
            dict(
                targets=8,
                receptions=6,
                receiving_yards=75,
                receiving_tds=1,
                carries=4,
                rushing_yards=12,
                rushing_tds=1,
            ),
            (12, 10, 87, 2, 0.75, 9.375, 12.5, 3.0, 8.7),
        ),
    ],
    ids=["receiving_only", "rushing_only", "dual_threat"],
)
def test_worked_production_examples(row, changes, expected):
    source = dict(row, **changes)
    actual = calculate_player_game_usage([source])[0]
    for name, value in zip(METRIC_FIELDS, expected, strict=True):
        if value is None:
            assert actual[name] is None
        else:
            assert actual[name] == pytest.approx(value)
    assert tuple(actual) == FEATURE_FIELDS
    assert actual["feature_version"] == PLAYER_GAME_USAGE_VERSION
    assert {name: actual[name] for name in REQUIRED_FIELDS} == source


def test_zero_denominators_are_undefined_and_observed_zero_rate_is_zero(row):
    actual = calculate_player_game_usage([row])[0]
    assert [actual[name] for name in METRIC_FIELDS[:4]] == [0, 0, 0, 0]
    assert all(actual[name] is None for name in METRIC_FIELDS[4:])
    no_catches = calculate_player_game_usage([dict(row, targets=4)])[0]
    assert no_catches["catch_rate"] == 0.0
    assert no_catches["yards_per_target"] == 0.0
    assert no_catches["yards_per_reception"] is None
    assert no_catches["yards_per_touch"] is None


def test_negative_yardage_is_preserved_in_totals_and_rates(row):
    actual = calculate_player_game_usage(
        [dict(row, targets=2, receptions=1, receiving_yards=-4, carries=2, rushing_yards=-6)]
    )[0]
    assert actual["scrimmage_yards"] == -10
    assert actual["yards_per_target"] == -2.0
    assert actual["yards_per_reception"] == -4.0
    assert actual["yards_per_carry"] == -3.0
    assert actual["yards_per_touch"] == pytest.approx(-10 / 3)


def test_lateral_yards_and_touchdown_without_targets_or_receptions(row):
    actual = calculate_player_game_usage([dict(row, receiving_yards=17, receiving_tds=1)])[0]
    assert actual["opportunities"] == actual["touches"] == 0
    assert actual["scrimmage_yards"] == 17
    assert actual["scrimmage_touchdowns"] == 1
    assert all(actual[name] is None for name in METRIC_FIELDS[4:])


def test_source_contract_does_not_add_receptions_targets_ordering(row):
    actual = calculate_player_game_usage([dict(row, targets=1, receptions=2)])[0]
    assert actual["catch_rate"] == 2.0
    assert actual["receptions"] == 2


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_fields_are_not_zero_filled(row, field):
    del row[field]
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([row])


@pytest.mark.parametrize("field", STAT_FIELDS)
@pytest.mark.parametrize("bad", [None, True, 1.0, "1", np.bool_(False)])
def test_stat_types_reuse_strict_ingestion_semantics(row, field, bad):
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([dict(row, **{field: bad})])


@pytest.mark.parametrize(
    "field", ["targets", "receptions", "receiving_tds", "carries", "rushing_tds"]
)
def test_negative_counts_rejected(row, field):
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([dict(row, **{field: -1})])


@pytest.mark.parametrize("field", STAT_FIELDS)
def test_stat_integer_overflow_rejected(row, field):
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([dict(row, **{field: 2**31})])


@pytest.mark.parametrize("field", ["receiving_yards", "rushing_yards"])
def test_yardage_underflow_rejected(row, field):
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([dict(row, **{field: -(2**31) - 1})])


@pytest.mark.parametrize("field", IDENTITY_FIELDS)
@pytest.mark.parametrize("bad", [None, True, 1.0, "1", 0, -1, 2**63])
def test_supplied_canonical_id_types_and_range(row, field, bad):
    with pytest.raises(ValueError, match=field):
        calculate_player_game_usage([dict(row, **{field: bad})])


def test_supported_integral_scalars_and_aggregate_bounds(row):
    source = {name: np.int64(value) for name, value in row.items()}
    source.update(
        game_id=2**63 - 1,
        targets=2**31 - 1,
        receptions=2**31 - 1,
        receiving_yards=-(2**31),
        carries=2**31 - 1,
        rushing_yards=2**31 - 1,
    )
    actual = calculate_player_game_usage([source])[0]
    assert actual["opportunities"] == 2 * (2**31 - 1)
    assert actual["touches"] == 2 * (2**31 - 1)
    assert actual["scrimmage_yards"] == -1
    assert all(type(actual[name]) is int for name in REQUIRED_FIELDS)


@pytest.mark.parametrize("changes", [{}, {"team_id": 9}, {"targets": 2}, {"publication_id": 8}])
def test_duplicate_grain_ignores_team_stat_or_publication_differences(row, changes):
    source = [row, dict(row, **changes)]
    before = deepcopy(source)
    with pytest.raises(ValueError, match="Duplicate player-game"):
        calculate_player_game_usage(source)
    assert source == before


def test_distinct_players_games_and_input_order(row):
    source = [
        dict(row, game_id=101),
        dict(row, player_id=9),
        dict(row, game_id=99),
        dict(row),
    ]
    expected = calculate_player_game_usage(source)
    assert [(r["game_id"], r["player_id"]) for r in expected] == [
        (99, 8),
        (100, 8),
        (100, 9),
        (101, 8),
    ]
    assert calculate_player_game_usage(reversed(source)) == expected
    assert calculate_player_game_usage(source) == expected


def test_inputs_and_nested_metadata_are_preserved(row):
    source = [dict(row, source_metadata={"notes": ["synthetic"]}, unused_value="ignored")]
    before = deepcopy(source)
    actual = calculate_player_game_usage([MappingProxyType(source[0])])
    assert source == before
    assert "source_metadata" not in actual[0]
    actual[0]["targets"] = 999
    assert source == before


def test_validation_failure_does_not_mutate_prior_valid_rows(row):
    source = [row, dict(row, player_id=9, carries=None)]
    before = deepcopy(source)
    with pytest.raises(ValueError, match="carries"):
        calculate_player_game_usage(source)
    assert source == before


def test_uses_existing_stat_field_population():
    assert STAT_FIELDS is STATS


@pytest.mark.parametrize("bad", [None, 1, "row", b"row", {"game_id": 100}])
def test_invalid_batch_type(bad):
    with pytest.raises(ValueError, match="iterable"):
        calculate_player_game_usage(bad)


@pytest.mark.parametrize("bad", [None, 1, "row", []])
def test_invalid_row_type(bad):
    with pytest.raises(ValueError, match="mapping"):
        calculate_player_game_usage([bad])


def test_empty_input():
    assert calculate_player_game_usage([]) == []
