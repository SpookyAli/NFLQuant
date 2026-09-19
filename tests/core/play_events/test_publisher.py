"""Publisher batching, transaction boundaries, and result counts."""

from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock

import pytest

from nfl_quant.core.play_events import publisher


@pytest.mark.parametrize("batch_size", [0, -1, 1.5, True])
def test_invalid_batch_size(batch_size):
    engine = MagicMock()
    with pytest.raises(ValueError, match="positive integer"):
        publisher.publish_core_play_events(engine, [2018], batch_size)
    engine.connect.assert_not_called()


def test_empty_seasons():
    engine = MagicMock()
    with pytest.raises(ValueError, match="At least one season"):
        publisher.publish_core_play_events(engine, [])
    engine.connect.assert_not_called()


def setup_publisher(monkeypatch):
    mocks = {}
    for name in (
        "get_source_id",
        "load_game_mappings",
        "load_team_mappings",
        "iter_latest_raw_play_batches",
        "build_event_values",
        "upsert_play_events",
        "sync_external_ids",
    ):
        mocks[name] = MagicMock()
        monkeypatch.setattr(publisher, name, mocks[name])
    mocks["get_source_id"].return_value = 1
    mocks["load_game_mappings"].return_value = []
    mocks["load_team_mappings"].return_value = []
    mocks["iter_latest_raw_play_batches"].return_value = [[{}, {}], [{}]]
    mocks["build_event_values"].return_value = {"event_sequence": 1}
    mocks["upsert_play_events"].return_value = 0
    mocks["sync_external_ids"].return_value = 0
    return mocks


def test_seasons_batches_and_unchanged_summary(monkeypatch):
    mocks = setup_publisher(monkeypatch)
    engine = MagicMock()
    result = publisher.publish_core_play_events(engine, [2019, 2018, 2018], 2)
    assert result == publisher.PlayEventPublicationResult(1, 6, 0, 0)
    assert engine.connect.call_count == 2
    assert [
        call.kwargs["season"] for call in mocks["iter_latest_raw_play_batches"].call_args_list
    ] == [2018, 2019]
    assert [len(call.args[1]) for call in mocks["upsert_play_events"].call_args_list] == [
        2,
        1,
        2,
        1,
    ]
    assert mocks["sync_external_ids"].call_count == 2
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.assert_called_with(isolation_level="REPEATABLE READ")
    assert connection.execution_options.return_value.begin.call_count == 2
    with pytest.raises(FrozenInstanceError):
        result.events_changed = 7


def test_actual_change_counts(monkeypatch):
    mocks = setup_publisher(monkeypatch)
    mocks["upsert_play_events"].side_effect = [2, 1]
    mocks["sync_external_ids"].return_value = 3
    result = publisher.publish_core_play_events(MagicMock(), [2018])
    assert result == publisher.PlayEventPublicationResult(1, 3, 3, 3)


def test_failure_exits_transaction_before_external_sync(monkeypatch):
    mocks = setup_publisher(monkeypatch)
    mocks["build_event_values"].side_effect = [{}, {}, ValueError("Invalid team")]
    engine = MagicMock()
    with pytest.raises(ValueError, match="Invalid team"):
        publisher.publish_core_play_events(engine, [2018, 2019], 2)
    mocks["upsert_play_events"].assert_called_once()
    mocks["sync_external_ids"].assert_not_called()
    assert engine.connect.call_count == 1
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    assert connection.begin.return_value.__exit__.call_args.args[0] is ValueError
