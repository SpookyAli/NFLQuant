"""Real-source contract failures reproduced entirely with synthetic inputs."""

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_qb_context import builder, publisher, repository, validation
from nfl_quant.ingestion.nflverse import depth_charts
from nfl_quant.ingestion.nflverse.depth_chart_contract import (
    SNAPSHOT_FIELDS,
    WEEKLY_FIELDS,
    adapt_depth_chart,
)


def legacy_payload(week):
    return {
        **dict.fromkeys(WEEKLY_FIELDS),
        "season": 2024,
        "club_code": "KC",
        "week": week,
        "depth_team": 1,
        "formation": "Offense",
        "depth_position": "QB",
        "gsis_id": "g",
    }


@pytest.mark.parametrize("week", [None, 1])
def test_legacy_nullable_week_adapts_and_persists(monkeypatch, week):
    payload = legacy_payload(week)
    row = adapt_depth_chart(payload, source_partition_season=2024, observed_at=datetime.now(UTC))
    assert row["week"] == week
    assert row["raw_payload"]["week"] == week
    store, connection = MagicMock(), MagicMock()
    monkeypatch.setattr(depth_charts, "PlayerStore", lambda c: store)
    monkeypatch.setattr(depth_charts, "resolve_player", lambda *a, **kw: 1)
    connection.execute.return_value.rowcount = 1
    assert (
        depth_charts.insert_records(
            connection, season=2024, records=[row], source_id=1, ingestion_run_id=1
        )
        == 1
    )
    assert connection.execute.call_args.args[1]["week"] == week
    assert "raw.nflverse_depth_chart_weekly" in str(connection.execute.call_args.args[0])


def test_nonnull_partition_contradiction_still_rejected():
    payload = legacy_payload(None)
    payload["season"] = 2023
    with pytest.raises(ValueError, match="source partition"):
        adapt_depth_chart(payload, source_partition_season=2024, observed_at=datetime.now(UTC))


@pytest.mark.parametrize("target_week", [1, None])
def test_null_week_is_never_candidate(game_factory, source_factory, target_week):
    game = game_factory()
    game["week"] = target_week
    sources = [source_factory(week=None)]
    rows = builder.build_context_rows([game], sources)
    assert rows[0]["qb1_resolution_status"] == "missing"
    assert rows[0]["source_slice_rows"] == 0
    report = validation.validate_context(
        [game], sources, rows, {11}, [2024], raw_partition_counts={2024: 1}
    )
    assert not report["violations"]


@pytest.mark.parametrize("slot", [None, 1, 1.0, "1"])
def test_snapshot_slot_integer_and_nullable(monkeypatch, slot):
    payload = {
        **dict.fromkeys(SNAPSHOT_FIELDS),
        "pos_slot": slot,
        "pos_rank": 1,
        "team": "KC",
        "dt": "2026-01-01T12:00:00Z",
    }
    row = adapt_depth_chart(payload, source_partition_season=2025, observed_at=datetime.now(UTC))
    assert row["pos_slot"] is None if slot is None else type(row["pos_slot"]) is int
    assert row["pos_rank"] == 1 and type(row["pos_rank"]) is int
    connection = MagicMock()
    monkeypatch.setattr(depth_charts, "PlayerStore", lambda c: None)
    monkeypatch.setattr(depth_charts, "resolve_player", lambda *a, **kw: None)
    connection.execute.return_value.rowcount = 1
    depth_charts.insert_records(
        connection, season=2025, records=[row], source_id=1, ingestion_run_id=1
    )
    assert connection.execute.call_args.args[1]["pos_slot"] == row["pos_slot"]


def setup_publication(monkeypatch, games, sources, count):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    monkeypatch.setattr(publisher, "load_inputs", lambda c, s: (games, sources, {11}))
    count_mock = MagicMock(return_value=count)
    monkeypatch.setattr(publisher, "count_raw_partition_rows", count_mock)
    write = MagicMock(return_value=2)
    monkeypatch.setattr(publisher, "upsert_rows", write)
    return engine, count_mock, write


@pytest.mark.parametrize("season", [2024, 2025])
def test_absent_partition_refuses_publish_and_invalidates_false_green(
    monkeypatch, game_factory, season
):
    games = [game_factory(season=season)]
    engine, count, write = setup_publication(monkeypatch, games, [], 0)
    with pytest.raises(
        ValueError, match=f"No raw depth-chart source rows exist for season {season}"
    ):
        publisher.publish_qb_context(engine, [season])
    write.assert_not_called()
    assert count.call_args.args[1] == season
    false_green = builder.build_context_rows(games, [])
    assert all(r["qb1_resolution_status"] == "missing" for r in false_green)
    report = validation.validate_context(
        games, [], false_green, set(), [season], raw_partition_counts={season: 0}
    )
    assert report["violations"]
    assert "run ingestion first" in report["violations"][0]
    assert report["raw_partition_row_counts"] == {season: 0}


def test_no_targets_does_not_require_raw_partition(monkeypatch):
    engine, count, write = setup_publication(monkeypatch, [], [], 0)
    result = publisher.publish_qb_context(engine, [2026])
    assert result.feature_rows == result.rows_changed == 0
    write.assert_not_called()
    count.assert_not_called()
    report = validation.validate_context([], [], [], set(), [2026], raw_partition_counts={2026: 0})
    assert report["violations"] == []


@pytest.mark.parametrize("season", [2024, 2025])
def test_existing_slice_without_qb1_is_legitimate(
    monkeypatch, game_factory, source_factory, season
):
    games = [game_factory(season=season)]
    sources = [source_factory(season=season, depth_position="WR", pos_abb="WR")]
    engine, _, write = setup_publication(monkeypatch, games, sources, 1)
    publisher.publish_qb_context(engine, [season])
    rows = write.call_args.args[1]
    assert all(r["qb1_resolution_status"] == "missing" for r in rows)
    assert rows[0]["source_slice_rows"] == 1
    assert rows[0]["source_history_rows"] == 0
    assert rows[1]["source_slice_rows"] == 0
    assert rows[0]["source_max_observed_at"] == sources[0]["observed_at"]
    report = validation.validate_context(
        games, sources, rows, {11}, [season], raw_partition_counts={season: 1}
    )
    assert not report["violations"] and report["resolution_rate"] == 0
    rows[0]["source_slice_rows"] = 0
    corrupted = validation.validate_context(
        games, sources, rows, {11}, [season], raw_partition_counts={season: 1}
    )
    assert any("source_slice_rows" in error for error in corrupted["violations"])


@pytest.mark.parametrize("season,table", [(2024, "weekly"), (2025, "snapshot")])
def test_raw_count_is_partition_based_unfiltered(season, table):
    connection = MagicMock()
    connection.execute.return_value.scalar_one.return_value = 8
    assert repository.count_raw_partition_rows(connection, season) == 8
    sql, params = connection.execute.call_args.args
    assert f"raw.nflverse_depth_chart_{table}" in str(sql)
    assert "source_partition_season = :season" in str(sql)
    assert params == {"season": season}
    assert "snapshot_at" not in str(sql) and "pos_rank" not in str(sql)
    assert "week IS NOT NULL" not in str(sql)
