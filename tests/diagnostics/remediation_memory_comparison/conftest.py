"""Original-bound local control plus independently pinned synthetic arm manifests."""

import copy
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison.bindings import make_manifest
from nfl_quant.diagnostics.remediation_memory_comparison.campaign import create
from nfl_quant.diagnostics.remediation_memory_comparison.cli import run
from nfl_quant.diagnostics.remediation_profiling.artifacts import write_json
from nfl_quant.diagnostics.remediation_profiling.safety import no_database

ROOT = Path(__file__).resolve().parents[3]
CONTROL = ROOT / "tmp/mem02b-original-control"
WORKSPACE = ROOT.parents[1]


@pytest.fixture(scope="session")
def manifest():
    assert CONTROL.is_dir(), "Prepare the documented original-bound disposable QA clone first"
    for path in (ROOT / "src/nfl_quant/diagnostics/remediation_memory_comparison").glob("*.py"):
        destination = CONTROL / path.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    path = ROOT / "scripts/diagnostics/benchmark_player_identity_remediation_memory.py"
    shutil.copyfile(path, CONTROL / path.relative_to(ROOT))
    with no_database():
        return make_manifest(
            CONTROL,
            ROOT,
            WORKSPACE / "outputs/player_identity/acceptance/cp3363",
            WORKSPACE
            / "outputs/player_identity/acceptance"
            / "cp338b1_profiling_888f3edd51c54cf9b586a031d7a22e20",
            depth_rows=1,
            espn="123",
        )


@pytest.fixture
def changed_manifest(manifest):
    return copy.deepcopy(manifest)


@pytest.fixture(scope="session")
def completed(manifest, tmp_path_factory):
    directory = tmp_path_factory.mktemp("comparison_native_synthetic")
    path = directory / "manifest.json"
    write_json(path, manifest)
    campaign = directory / "campaign"
    create(path, campaign)
    paths, receipts = [], []
    # Six explicit offline test invocations; product CLI dispatches only one arm per call.
    for index, arm in enumerate(manifest["protocol"]["order"], 1):
        output = campaign / "attempts" / f"{index:02d}" / "run"
        receipts.append(
            run(
                path, arm, index, output, ROOT, expected_purpose="synthetic", campaign_root=campaign
            )
        )
        paths.append(output)
    return SimpleNamespace(paths=paths, receipts=receipts, manifest=manifest, campaign=campaign)
