"""CLI wiring without any live engine or experiment."""

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from nfl_quant.db import engine as engine_module
from nfl_quant.models.spread_home_margin_elo_context_ablation import runner
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import DEFAULT_OUTPUT_DIR


@pytest.fixture
def cli(monkeypatch):
    engine = Mock()
    build = Mock(return_value=engine)
    run = Mock(return_value={"metrics": {"synthetic": True}, "manifest": {}})
    monkeypatch.setattr(engine_module, "build_engine", build)
    monkeypatch.setattr(runner, "run_ablation", run)
    path = Path(__file__).resolve().parents[3] / (
        "scripts/modeling/run_spread_home_margin_elo_context_ablation.py"
    )
    spec = importlib.util.spec_from_file_location("elo_cli_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    build.assert_not_called()
    run.assert_not_called()
    return module, engine, build, run


@pytest.mark.parametrize("override", [False, True])
def test_success(cli, monkeypatch, capsys, tmp_path, override):
    module, engine, build, run = cli
    args = ["elo"] + (["--output-dir", str(tmp_path)] if override else [])
    monkeypatch.setattr(sys, "argv", args)
    module.main()
    build.assert_called_once_with()
    run.assert_called_once_with(engine, output_dir=tmp_path if override else DEFAULT_OUTPUT_DIR)
    engine.dispose.assert_called_once_with()
    assert json.loads(capsys.readouterr().out) == {"synthetic": True}


def test_failure_disposes_without_stdout(cli, monkeypatch, capsys):
    module, engine, _, run = cli
    monkeypatch.setattr(sys, "argv", ["elo"])
    run.side_effect = ValueError("synthetic failure")
    with pytest.raises(ValueError, match="synthetic failure"):
        module.main()
    engine.dispose.assert_called_once_with()
    assert capsys.readouterr().out == ""


def test_no_season_override(cli, monkeypatch):
    module, _, build, _ = cli
    monkeypatch.setattr(sys, "argv", ["elo", "--seasons", "2020"])
    with pytest.raises(SystemExit):
        module.main()
    build.assert_not_called()
