"""Reusable PBP coverage API and legacy CLI compatibility."""

from dataclasses import replace
from unittest.mock import MagicMock

import pytest

from nfl_quant.diagnostics import pbp_game_coverage as p
from scripts.diagnostics import check_pbp_game_coverage as cli


def fake_engine():
    engine = MagicMock()
    connection = engine.connect.return_value.execution_options.return_value.__enter__.return_value

    def execute(sql, params=None):
        result = MagicMock()
        if sql is p.SOURCE_ID_SQL:
            result.scalar_one.return_value = 1
        elif sql is p.RAW_SUMMARY_SQL:
            result.mappings.return_value.one.return_value = dict(rows=200, games=2)
        elif sql is p.STRUCTURAL_INTEGER_SQL:
            result.mappings.return_value.one.return_value = dict(
                play_id_non_integer=0, drive_non_integer=0, qtr_non_integer=0, down_non_integer=0
            )
        elif sql is p.RAW_BY_SEASON_SQL:
            result.mappings.return_value.all.return_value = [dict(season=2026, rows=200, games=2)]
        elif sql is p.CORE_BY_STATUS_SQL:
            result.mappings.return_value.all.return_value = [
                dict(game_status="final", games=2),
                dict(game_status="scheduled", games=1),
            ]
        else:
            result.scalars.return_value = (
                ["scheduled-diagnostic"] if sql is p.NON_FINAL_PBP_GAME_IDS_SQL else []
            )
        return result

    connection.execute.side_effect = execute
    return engine, connection


def test_library_snapshot_and_diagnostic_nonfinal():
    engine, connection = fake_engine()
    report = p.validate_pbp_game_coverage(engine, [2026, 2026])
    assert report.violation_count == 0
    assert report.non_final_pbp_games == ("scheduled-diagnostic",)
    engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    connection.begin.assert_called_once()
    assert str(connection.execute.call_args_list[0].args[0]) == "SET TRANSACTION READ ONLY"
    assert connection.execute.call_count == 10
    connection.begin.return_value.__exit__.assert_called_once()
    engine.dispose.assert_not_called()
    assert all(
        str(call.args[0]).lstrip().startswith("SELECT")
        for call in connection.execute.call_args_list[1:]
    )


@pytest.mark.parametrize(
    "field", ["unresolved", "final_without_external_id", "final_missing_pbp", "structural"]
)
def test_original_failure_criteria(field):
    engine, _ = fake_engine()
    report = p.validate_pbp_game_coverage(engine, [2026])
    bad = replace(
        report, **{field: (("play_id_non_integer", 1),) if field == "structural" else ("missing",)}
    )
    assert bad.violation_count == 1


@pytest.mark.parametrize("fails", [False, True])
def test_legacy_cli_output_exit_disposal(monkeypatch, capsys, fails):
    engine, _ = fake_engine()
    report = p.validate_pbp_game_coverage(engine, [2026])
    if fails:
        report = replace(report, final_missing_pbp=("missing",))
    monkeypatch.setattr(cli, "build_engine", lambda: engine)
    monkeypatch.setattr(cli, "validate_pbp_game_coverage", lambda *args: report)
    monkeypatch.setattr("sys.argv", ["run", "--seasons", "2026"])
    if fails:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
    else:
        cli.main()
    output = capsys.readouterr().out
    assert "Raw PBP rows:            200" in output
    assert "2026: 2 games, 200 rows" in output
    assert "Final Core games:        2" in output
    assert f"PBP GAME COVERAGE: {'FAIL (1 violations)' if fails else 'PASS'}" in output
    assert "Non-final Core games already containing raw PBP:" in output
    engine.dispose.assert_called_once()
