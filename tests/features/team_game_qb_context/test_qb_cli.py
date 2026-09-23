"""Entry points exercise injected services only; no network or PostgreSQL."""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_qb_context.builder import build_context_rows
from nfl_quant.features.team_game_qb_context.publisher import PublicationResult
from nfl_quant.ingestion.nflverse.depth_charts import DepthChartIngestionResult


def load_script(name):
    root = Path(__file__).resolve().parents[3]
    category = "ingestion" if name == "ingest_nflverse_depth_charts" else "features"
    spec = importlib.util.spec_from_file_location(
        name, root / "scripts" / category / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("season", [2024, 2025])
def test_validator_cli_fails_empty_raw_partition(
    monkeypatch, tmp_path, game_factory, capsys, season
):
    module, engine = load_script("validate_team_game_qb_context"), MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    games = [game_factory(season=season)]
    false_green = build_context_rows(games, [])
    for row in false_green:
        row["updated_at"] = datetime(2026, 9, 1, tzinfo=UTC)
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "load_inputs", lambda c, s: (games, [], set()))
    monkeypatch.setattr(module, "load_stored", lambda c, s: false_green)
    monkeypatch.setattr(module, "count_raw_partition_rows", lambda c, s: 0)
    baseline = tmp_path / "must_not_write.json"
    monkeypatch.setattr(
        "sys.argv", ["validate", "--seasons", str(season), "--write-baseline", str(baseline)]
    )
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 1
    output = capsys.readouterr().out
    assert "raw_partition_row_counts" in output and "run ingestion first" in output
    assert "Validation passed" not in output and not baseline.exists()


@pytest.mark.parametrize(
    "script,service,result",
    [
        ("ingest_nflverse_depth_charts", "ingest_depth_charts", DepthChartIngestionResult(1, 2, 0)),
        ("publish_team_game_qb_context", "publish_qb_context", PublicationResult(1, 2, 0)),
    ],
)
def test_write_clis_require_explicit_seasons(monkeypatch, capsys, script, service, result):
    module, engine = load_script(script), MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    action = MagicMock(return_value=result)
    monkeypatch.setattr(module, service, action)
    monkeypatch.setattr("sys.argv", [script, "--seasons", "2024", "2025"])
    module.main()
    action.assert_called_once_with(engine, [2024, 2025])
    engine.dispose.assert_called_once()
    assert "0" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", [script])
    with pytest.raises(SystemExit):
        module.main()


def test_validator_readonly_baseline_success_and_failure(
    monkeypatch, tmp_path, game_factory, source_factory, capsys
):
    module, engine = load_script("validate_team_game_qb_context"), MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    games, sources = [game_factory()], [source_factory()]
    rows = build_context_rows(games, sources)
    for row in rows:
        row["updated_at"] = datetime(2026, 9, 1, tzinfo=UTC)
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "count_raw_partition_rows", lambda c, s: 1)
    monkeypatch.setattr(module, "load_inputs", lambda c, s: (games, sources, {11}))
    monkeypatch.setattr(module, "load_stored", lambda c, s: rows)
    path = tmp_path / "before.json"
    monkeypatch.setattr(
        "sys.argv", ["validate", "--seasons", "2024", "--write-baseline", str(path)]
    )
    module.main()
    assert path.exists()
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    monkeypatch.setattr("sys.argv", ["validate", "--seasons", "2024", "--baseline", str(path)])
    module.main()
    assert "Validation passed" in capsys.readouterr().out
    rows[0]["updated_at"] = datetime(2026, 9, 2, tzinfo=UTC)
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 1
    assert "No-op baseline differs" in capsys.readouterr().out
