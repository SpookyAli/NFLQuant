import json
import sys
from pathlib import Path

import scripts.modeling.run_spread_home_margin_venue_travel_ablation as cli_module


class FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    def dispose(self) -> None:
        self.disposed = True


def test_cli_runs_ablation_and_disposes_engine(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    engine = FakeEngine()

    received: dict = {}

    def fake_build_engine() -> FakeEngine:
        return engine

    def fake_run_ablation(
        supplied_engine,
        *,
        output_dir: Path,
    ) -> dict:
        received["engine"] = supplied_engine
        received["output_dir"] = output_dir

        return {
            "metrics": {
                "experiment_version": (
                    "spread_home_margin_venue_travel_context_ablation_v1"
                ),
                "promotion_gate": {
                    "promotion_eligible": False,
                },
            },
            "manifest": {},
        }

    monkeypatch.setattr(
        cli_module,
        "build_engine",
        fake_build_engine,
    )

    monkeypatch.setattr(
        cli_module,
        "run_ablation",
        fake_run_ablation,
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_spread_home_margin_venue_travel_ablation.py",
            "--output-dir",
            str(tmp_path),
        ],
    )

    cli_module.main()

    assert (
        received["engine"]
        is engine
    )

    assert (
        received["output_dir"]
        == tmp_path
    )

    assert (
        engine.disposed
        is True
    )

    output = json.loads(
        capsys.readouterr().out
    )

    assert (
        output[
            "experiment_version"
        ]
        == (
            "spread_home_margin_venue_travel_context_ablation_v1"
        )
    )

    assert (
        output[
            "promotion_gate"
        ][
            "promotion_eligible"
        ]
        is False
    )