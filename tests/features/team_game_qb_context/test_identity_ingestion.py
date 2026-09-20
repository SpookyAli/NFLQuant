"""Namespace identity and two-era source adaptation without network/database calls."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import polars as pl
import pytest

from nfl_quant.core.players.identity import resolve_player
from nfl_quant.ingestion.nflverse import depth_charts as ingest
from nfl_quant.ingestion.nflverse.depth_chart_contract import (
    SNAPSHOT_FIELDS,
    WEEKLY_FIELDS,
    adapt_depth_chart,
)


class MemoryStore:
    def __init__(self):
        self.ids, self.count = {}, 0

    def lookup(self, kind, value):
        return self.ids.get((kind, value))

    def create(self):
        self.count += 1
        return self.count

    def attach(self, kind, value, player):
        assert self.ids.setdefault((kind, value), player) == player


@pytest.mark.parametrize(
    "ids", [{"gsis_id": "00-001"}, {"espn_id": 123}, {"gsis_id": "00-001", "espn_id": "123"}]
)
def test_identity_create_and_resolve(ids):
    store = MemoryStore()
    assert resolve_player(store, **ids) == resolve_player(store, **ids) == 1
    assert store.count == 1


@pytest.mark.parametrize("first", ["gsis_id", "espn_id"])
def test_attach_second_identifier(first):
    store = MemoryStore()
    ids = {"gsis_id": "00-001", "espn_id": "123"}
    player = resolve_player(store, **{first: ids[first]})
    assert resolve_player(store, **ids) == player
    assert resolve_player(store, gsis_id=ids["gsis_id"]) == player
    assert resolve_player(store, espn_id=ids["espn_id"]) == player


def test_identity_conflict_and_anonymous():
    store = MemoryStore()
    resolve_player(store, gsis_id="g")
    resolve_player(store, espn_id="e")
    with pytest.raises(ValueError, match="Conflicting"):
        resolve_player(store, gsis_id="g", espn_id="e")
    assert resolve_player(store) is None
    assert store.count == 2


def test_raw_insert_idempotence_versions_and_both_legacy_ids(monkeypatch):
    store, versions = MemoryStore(), set()
    monkeypatch.setattr(ingest, "PlayerStore", lambda c: store)

    class Connection:
        def execute(self, statement, params):
            assert "ON CONFLICT (source_id, source_partition_season, source_record_hash)" in str(
                statement
            )
            assert "DO NOTHING" in str(statement)
            key = (
                params["source_id"],
                params["source_partition_season"],
                params["source_record_hash"],
            )
            inserted = int(key not in versions)
            versions.add(key)
            return SimpleNamespace(rowcount=inserted)

    source = payload(2024)
    source.update(gsis_id="g", espn_id="e")
    row = adapt_depth_chart(source, source_partition_season=2024, observed_at=datetime.now(UTC))
    kwargs = {"season": 2024, "records": [row], "source_id": 1, "ingestion_run_id": 1}
    assert ingest.insert_records(Connection(), **kwargs) == 1
    assert ingest.insert_records(Connection(), **kwargs) == 0
    assert store.lookup("gsis", "g") == store.lookup("espn", "e") == 1
    source["depth_team"] = 2
    kwargs["records"] = [
        adapt_depth_chart(source, source_partition_season=2024, observed_at=datetime.now(UTC))
    ]
    assert ingest.insert_records(Connection(), **kwargs) == 1
    assert len(versions) == 2 and store.count == 1


def payload(season):
    result = dict.fromkeys(WEEKLY_FIELDS if season <= 2024 else SNAPSHOT_FIELDS)
    if season <= 2024:
        result.update(
            season=season,
            week=1.0,
            club_code="KC",
            depth_team=1.0,
            formation="Offense",
            depth_position="QB",
            full_name="Same Name",
        )
    else:
        result.update(dt="2026-01-10T12:00:00Z", team="KC", pos_rank=1.0, espn_id=123.0)
    return result


@pytest.mark.parametrize("season", [2024, 2025])
def test_adapt_idempotence_partition_raw_preservation(season):
    original = payload(season)
    now = datetime.now(UTC)
    first = adapt_depth_chart(original, source_partition_season=season, observed_at=now)
    second = adapt_depth_chart(
        original, source_partition_season=season, observed_at=now + timedelta(days=1)
    )
    assert first["source_record_hash"] == second["source_record_hash"]
    assert first["raw_payload"] == original
    if season == 2025:
        assert first["snapshot_at"].year == 2026 and first["source_partition_season"] == 2025
        assert first["espn_id"] == "123"
        original["pos_rank"], original["espn_id"] = "1", "123"
        assert (
            adapt_depth_chart(original, source_partition_season=season, observed_at=now)[
                "source_record_hash"
            ]
            == first["source_record_hash"]
        )
        original["pos_rank"] = 2
    else:
        assert first["depth_team"] == "1"
        original["depth_team"] = 2
    assert (
        adapt_depth_chart(original, source_partition_season=season, observed_at=now)[
            "source_record_hash"
        ]
        != first["source_record_hash"]
    )


def test_invalid_contract_and_unzoned_snapshot():
    row = payload(2025)
    row["dt"] = "2026-01-10 12:00:00"
    assert (
        adapt_depth_chart(row, source_partition_season=2025, observed_at=datetime.now(UTC))[
            "snapshot_at"
        ].tzinfo
        == UTC
    )
    with pytest.raises(ValueError, match="timezone"):
        adapt_depth_chart(row, source_partition_season=2025, observed_at=datetime.now())
    with pytest.raises(ValueError, match="Missing"):
        adapt_depth_chart({}, source_partition_season=2024, observed_at=datetime.now(UTC))


def test_ingestion_partition_routing_and_atomic_failure(monkeypatch):
    engine, calls = MagicMock(), []
    monkeypatch.setattr(ingest, "ensure_nflverse_source", lambda c: 3)
    monkeypatch.setattr(ingest, "create_ingestion_run", lambda *a, **k: 7)
    succeeded, failed = MagicMock(), MagicMock()
    monkeypatch.setattr(ingest, "mark_ingestion_succeeded", succeeded)
    monkeypatch.setattr(ingest, "mark_ingestion_failed", failed)
    monkeypatch.setattr(
        ingest.nfl, "load_depth_charts", lambda seasons: pl.DataFrame([payload(seasons[0])])
    )

    def insert(c, **kw):
        calls.append(kw)
        return 1

    monkeypatch.setattr(ingest, "insert_records", insert)
    result = ingest.ingest_depth_charts(engine, [2025, 2024])
    assert result.records_inserted == 2
    assert [r["season"] for r in calls] == [2024, 2025]
    assert "snapshot_at" not in calls[0]["records"][0]
    assert "snapshot_at" in calls[1]["records"][0]
    succeeded.assert_called_once()
    failed.assert_not_called()

    def fail(c, **kw):
        if kw["season"] == 2025:
            raise ValueError("identity conflict")
        return 1

    monkeypatch.setattr(ingest, "insert_records", fail)
    with pytest.raises(ValueError, match="identity conflict"):
        ingest.ingest_depth_charts(engine, [2024, 2025])
    assert failed.call_args.kwargs["records_inserted"] == 1
