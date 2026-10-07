"""Independent validator API supports multiple seasons in one read-only snapshot."""

from unittest.mock import MagicMock

from nfl_quant.features.team_game_pregame_pbp.validation import validate_pregame_pbp


def test_multi_season_library_report():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value.execution_options.return_value
    result = connection.execute.return_value.mappings.return_value
    result.all.return_value = [{"game_id": 10, "violation": "missing"}]
    result.one.return_value = dict(feature_rows=12, max_updated_at=None)
    report = validate_pregame_pbp(engine, [2026, 2025, 2026])
    assert [r.season for r in report.seasons] == [2025, 2026]
    assert report.violation_count == 2
    assert report.seasons[0].feature_rows == 12
    assert dict(report.seasons[0].violations[0]) == dict(game_id=10, violation="missing")
    assert connection.execute.call_count == 5
    assert str(connection.execute.call_args_list[0].args[0]) == "SET TRANSACTION READ ONLY"
    engine.connect.return_value.__exit__.assert_called_once()
    engine.dispose.assert_not_called()
