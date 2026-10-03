import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from .test_prospective import result


@pytest.fixture
def cli():
    path = (
        Path(__file__).resolve().parents[3] / "scripts/modeling/run_spread_home_margin_champion.py"
    )
    spec = importlib.util.spec_from_file_location("champion_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("fails", [False, True])
def test_cli_dispatch_disposal(cli, monkeypatch, tmp_path, capsys, fails):
    engine = Mock()
    factory = Mock(return_value=engine)
    response = result()
    response.manifest.update(
        training_cutoff_at="2026-10-02T00:15:00+00:00", training_rows=2275, training_seasons=[2026]
    )
    runner = Mock(return_value=response, side_effect=RuntimeError("failure") if fails else None)
    monkeypatch.setattr(cli, "build_engine", factory)
    monkeypatch.setattr(cli, "run_spread_home_margin_champion", runner)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run",
            "--season",
            "2026",
            "--week",
            "4",
            "--output-dir",
            str(tmp_path / "out"),
            "--artifact-dir",
            str(tmp_path / "art"),
        ],
    )
    if fails:
        with pytest.raises(RuntimeError, match="failure"):
            cli.main()
    else:
        cli.main()
        output = capsys.readouterr().out
        for text in (
            "Champion contract: spread_home_margin_champion_v1",
            "Active model: spread_home_margin_ridge_elo_v1",
            "Rollback model: spread_home_margin_ridge_v1",
            "Target games: 16",
            "Predictions generated: 16",
            "Training rows: 2275",
            "Historical Elo version: team_game_elo_context_v1",
            "Prospective Elo version: team_game_elo_prospective_v1",
            "Artifact path: artifact",
        ):
            assert text in output
    factory.assert_called_once_with()
    engine.dispose.assert_called_once_with()
    runner.assert_called_once_with(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=tmp_path / "art"
    )


@pytest.mark.parametrize(
    "flag",
    [
        "--model",
        "--champion",
        "--fallback",
        "--rollback",
        "--alpha",
        "--features",
        "--solver",
        "--elo-k",
        "--elo-hfa",
    ],
)
def test_no_selection_or_tuning_flags(cli, monkeypatch, flag):
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "4", flag, "value"])
    with pytest.raises(SystemExit):
        cli.parse_args()


def test_required_arguments_and_defaults(cli, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run"])
    with pytest.raises(SystemExit):
        cli.parse_args()
    monkeypatch.setattr(sys, "argv", ["run", "--season", "2026", "--week", "4"])
    args = cli.parse_args()
    assert args.output_dir == cli.DEFAULT_OUTPUT_DIR
    assert args.artifact_dir == cli.DEFAULT_ARTIFACT_DIR
