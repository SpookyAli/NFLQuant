"""Atomic ingestion orchestration using mocked NFLverse and transaction rollback."""

import importlib.util
import sys
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import polars as pl
import pytest
from test_player_stats_contract import payload
from test_player_stats_repository import Connection

from nfl_quant.ingestion.nflverse import player_stats as p


class Engine:
    def __init__(self):
        self.c = Connection()
        self.status = None
        self.metadata = {}
        self.next_run_id = 1

    @contextmanager
    def begin(self):
        saved = deepcopy((self.c.versions, self.c.memberships, self.status, self.metadata))
        try:
            yield self.c
        except BaseException:
            self.c.versions, self.c.memberships, self.status, self.metadata = saved
            raise


@pytest.fixture
def setup(monkeypatch):
    engine = Engine()
    monkeypatch.setattr(p, "ensure_nflverse_source", lambda c: 1)

    def create(c, **kw):
        assert kw["source_id"] == 1 and kw["dataset_name"] == "player_stats_weekly"
        engine.status = "running"
        run_id = engine.next_run_id
        engine.next_run_id += 1
        return run_id

    def success(c, **kw):
        engine.status = "succeeded"
        engine.metadata = kw

    def fail(c, **kw):
        engine.status = "failed"
        engine.metadata = kw

    monkeypatch.setattr(p, "create_ingestion_run", create)
    monkeypatch.setattr(p, "mark_ingestion_succeeded", success)
    monkeypatch.setattr(p, "mark_ingestion_failed", fail)
    calls = []

    def load(*, seasons, summary_level):
        assert summary_level == "week"
        assert len([s for s, params in engine.c.calls if "pg_advisory_xact_lock" in str(s)]) >= 1
        calls.append(seasons)
        return pl.DataFrame([payload(season=seasons[0])])

    monkeypatch.setattr(p.nfl, "load_player_stats", load)
    return engine, calls


def test_success_counter_metadata_and_additional_fields(setup, caplog):
    engine, calls = setup
    with caplog.at_level("INFO", logger=p.__name__):
        result = p.ingest_player_stats(engine, [2025, 2024, 2024], batch_size=1)
    assert result.seasons == (2024, 2025) and calls == [[2024], [2025]]
    assert (
        result.records_extracted
        == result.new_versions_inserted
        == result.observations_inserted
        == 2
    )
    assert result.existing_versions_reused == 0
    assert engine.status == "succeeded" and engine.metadata["records_inserted"] == 2
    assert "extra_stat" in result.additional_source_fields[0][1]
    assert "additional source fields" in caplog.text
    assert all(record.levelname == "INFO" for record in caplog.records)
    assert "drift" not in caplog.text.lower()


@pytest.mark.parametrize("bad_source", [True, False])
def test_later_season_failure_rolls_back_everything(setup, monkeypatch, bad_source):
    engine, calls = setup
    original = p.nfl.load_player_stats

    def load(**kw):
        if kw["seasons"] == [2025]:
            if bad_source:
                raise RuntimeError("secret url")
            return pl.DataFrame([payload(season=2025, targets=None)])
        return original(**kw)

    monkeypatch.setattr(p.nfl, "load_player_stats", load)
    with pytest.raises((RuntimeError, ValueError)):
        p.ingest_player_stats(engine, [2024, 2025])
    assert engine.status == "failed" and engine.metadata["records_inserted"] == 0
    assert not engine.c.versions and not engine.c.memberships
    assert "secret" not in engine.metadata["error_message"]


def test_reingestion_counts(setup):
    engine, calls = setup
    first = p.ingest_player_stats(engine, [2024])
    assert (
        first.records_extracted,
        first.new_versions_inserted,
        first.existing_versions_reused,
        first.observations_inserted,
    ) == (1, 1, 0, 1)
    original_versions = deepcopy(engine.c.versions)
    original_memberships = deepcopy(engine.c.memberships)
    result = p.ingest_player_stats(engine, [2024])
    assert result.ingestion_run_id != first.ingestion_run_id
    assert result.records_extracted == 1
    assert result.new_versions_inserted == 0 and result.existing_versions_reused == 1
    assert result.observations_inserted == 1
    assert len(engine.c.versions) == 1 and len(engine.c.memberships) == 2
    assert engine.c.versions == original_versions
    version = next(iter(engine.c.versions.values()))
    assert version["ingestion_run_id"] == first.ingestion_run_id
    version_id = version["raw_player_stats_id"]
    assert (
        engine.c.memberships[(first.ingestion_run_id, version_id)]
        == original_memberships[(first.ingestion_run_id, version_id)]
    )
    assert (result.ingestion_run_id, version_id) in engine.c.memberships
    assert engine.metadata["ingestion_run_id"] == result.ingestion_run_id
    assert engine.metadata["records_inserted"] == 0


def test_persistence_failure_rolls_back_versions_and_observations(setup, monkeypatch):
    engine, calls = setup
    original = p.persist_records

    def fail_after_write(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("write failed")

    monkeypatch.setattr(p, "persist_records", fail_after_write)
    with pytest.raises(RuntimeError):
        p.ingest_player_stats(engine, [2024])
    assert not engine.c.versions and not engine.c.memberships
    assert engine.status == "failed" and engine.metadata["records_inserted"] == 0


def test_failed_later_snapshot_retains_preexisting_versions(setup, monkeypatch):
    engine, calls = setup
    p.ingest_player_stats(engine, [2024])
    before = deepcopy(engine.c.versions)
    original = p.nfl.load_player_stats

    def fail(**kwargs):
        if kwargs["seasons"] == [2025]:
            raise RuntimeError("load failed")
        return original(**kwargs)

    monkeypatch.setattr(p.nfl, "load_player_stats", fail)
    with pytest.raises(RuntimeError):
        p.ingest_player_stats(engine, [2024, 2025])
    assert engine.c.versions == before
    assert engine.status == "failed"


@pytest.mark.parametrize(
    "seasons,batch", [([], 1), ([True], 1), ([2024], 0), ([2024], True), ([2024], 1.5)]
)
def test_options_fail_before_metadata(setup, seasons, batch):
    engine, calls = setup
    with pytest.raises(ValueError):
        p.ingest_player_stats(engine, seasons, batch_size=batch)
    assert engine.status is None and not calls


def test_cli_required_and_summary(setup, monkeypatch, capsys):
    engine, calls = setup
    engine.dispose = lambda: None
    path = Path(__file__).resolve().parents[3] / "scripts/ingestion/ingest_nflverse_player_stats.py"
    spec = importlib.util.spec_from_file_location("player_stats_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(sys, "argv", ["ingest"])
    with pytest.raises(SystemExit):
        module.parse_args()
    monkeypatch.setattr(sys, "argv", ["ingest", "--seasons", "2024", "--batch-size", "10"])
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    assert module.main() == 0
    assert "new_versions_inserted: 1" in capsys.readouterr().out
