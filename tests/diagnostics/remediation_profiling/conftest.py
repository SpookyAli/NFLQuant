"""Independent synthetic archive anchor. Never modifies the historical archive."""

import pytest

from nfl_quant.diagnostics.remediation_profiling import artifacts
from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum, write_json
from nfl_quant.diagnostics.remediation_profiling.catalog import MANIFEST, REPORTS
from nfl_quant.diagnostics.remediation_profiling.safety import no_database
from nfl_quant.diagnostics.remediation_profiling.synthetic import SyntheticEngine, evidence, run


@pytest.fixture
def custody(tmp_path, monkeypatch):
    root, fixture = tmp_path / "archive", tmp_path / "fixture"
    root.mkdir()
    fixture.mkdir()
    with no_database():
        report = run(SyntheticEngine(), evidence(fixture))
    entries = []
    for name in [MANIFEST, *REPORTS, *(f"other-{i}.json" for i in range(6))]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, report if name in REPORTS else dict(synthetic=True))
        entries.append(
            dict(
                Target=str(path),
                Source="NOT_READ",
                Bytes=path.stat().st_size,
                SHA256=checksum(path).upper(),
            )
        )
    write_json(root / "archive_inventory.json", entries)
    monkeypatch.setattr(
        artifacts, "HISTORICAL_ARCHIVE_INVENTORY_SHA256", checksum(root / "archive_inventory.json")
    )
    return root
