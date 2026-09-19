"""Publication summaries, batching, input validation, and season atomicity."""

from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.game_feature_matrix import publisher


@pytest.mark.parametrize(
    "seasons, size",
    [([], 500), ([2018], 0), ([2018], -1), ([2018], True), ([2018], 1.5), ([2018], "500")],
)
def test_matrix_argument_validation(seasons, size):
    engine = MagicMock()
    with pytest.raises(ValueError):
        publisher.publish_game_model_matrix(engine, seasons, size)
    engine.connect.assert_not_called()


def test_publication_counts_and_noop(monkeypatch, matrix_source_factory):
    def sources(connection, *, season):
        final = matrix_source_factory(season)
        scheduled = matrix_source_factory(season + 100, status="scheduled")
        for source in (final, scheduled):
            source["game"]["season"] = season
        return [final, scheduled]

    loader = MagicMock(side_effect=sources)
    monkeypatch.setattr(publisher, "load_matrix_sources", loader)
    stored = {}
    sizes = []

    def persist(connection, rows):
        sizes.append(len(rows))
        changed = 0
        for row in rows:
            key = (row["game_id"], row["matrix_version"])
            if stored.get(key) != row:
                changed += 1
                stored[key] = dict(row)
        return changed

    monkeypatch.setattr(publisher, "upsert_matrix_rows", persist)
    engine = MagicMock()
    first = publisher.publish_game_model_matrix(engine, [2019, 2018, 2018], 500)
    assert (
        first.target_games,
        first.matrix_rows,
        first.labeled_rows,
        first.unlabeled_rows,
        first.rows_changed,
    ) == (4, 4, 2, 2, 4)
    assert sizes == [2, 2]
    assert [call.kwargs["season"] for call in loader.call_args_list] == [2018, 2019]
    second = publisher.publish_game_model_matrix(engine, [2018, 2019])
    assert second.rows_changed == 0
    assert len(stored) == 4
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.assert_called_with(isolation_level="REPEATABLE READ")
    assert connection.execution_options.return_value.begin.call_count == 4
    with pytest.raises(FrozenInstanceError):
        first.rows_changed = 0


def test_empty_season(monkeypatch):
    monkeypatch.setattr(publisher, "load_matrix_sources", MagicMock(return_value=[]))
    persist = MagicMock()
    monkeypatch.setattr(publisher, "upsert_matrix_rows", persist)
    result = publisher.publish_game_model_matrix(MagicMock(), [2018])
    assert result.target_games == result.matrix_rows == result.rows_changed == 0
    persist.assert_not_called()


def test_failed_season_rolls_back_after_prior_commit(monkeypatch, matrix_source_factory):
    invalid = matrix_source_factory(30)
    invalid["away"] = None
    loader = MagicMock(
        side_effect=[
            [matrix_source_factory(10)],
            [matrix_source_factory(20), invalid],
        ]
    )
    monkeypatch.setattr(publisher, "load_matrix_sources", loader)
    persist = MagicMock(return_value=1)
    monkeypatch.setattr(publisher, "upsert_matrix_rows", persist)
    engine = MagicMock()
    with pytest.raises(ValueError, match="missing away"):
        publisher.publish_game_model_matrix(engine, [2018, 2019, 2020], 1)
    assert persist.call_count == 2
    assert engine.connect.call_count == 2
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    exits = connection.begin.return_value.__exit__.call_args_list
    assert exits[0].args[0] is None
    assert exits[1].args[0] is ValueError


def test_duplicate_source_game_rejected(monkeypatch, matrix_source_factory):
    monkeypatch.setattr(
        publisher,
        "load_matrix_sources",
        MagicMock(
            return_value=[
                matrix_source_factory(),
                matrix_source_factory(),
            ]
        ),
    )
    with pytest.raises(ValueError, match="Duplicate target"):
        publisher.publish_game_model_matrix(MagicMock(), [2018])
