"""Exclusive diagnostic output, archive custody and accepted semantic comparisons."""

import importlib
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from .catalog import ACCEPTED_HEAD, MANIFEST, MERGED_BASE, REPORTS, SOURCE_FILES


class DiagnosticError(Exception):
    """Fixed safe codes only; never propagate driver exceptions or secret inputs."""


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def checksum(path):
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
        handle.write("\n")


def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=False, timeout=20
    )
    if result.returncode:
        raise DiagnosticError("PROVENANCE_FAILED")
    return result.stdout.decode("utf-8")


def provenance(repo):
    repo = Path(repo).resolve()
    git(repo, "merge-base", "--is-ancestor", ACCEPTED_HEAD, MERGED_BASE)
    if git(repo, "diff", ACCEPTED_HEAD, MERGED_BASE, "--", *SOURCE_FILES):
        raise DiagnosticError("ACCEPTED_TREE_MISMATCH")
    files = []
    for name in SOURCE_FILES:
        path = repo / name
        accepted = git(repo, "show", f"{MERGED_BASE}:{name}")
        # Git's checkout EOL conversion is not semantic source drift.
        if path.read_text(encoding="utf-8") != accepted.replace("\r\n", "\n"):
            raise DiagnosticError("ACCEPTED_SOURCE_MODIFIED")
        module = importlib.import_module(
            name.removeprefix("src/").removesuffix(".py").replace("/", ".")
        )
        if (
            not path.resolve().is_relative_to(repo)
            or Path(module.__file__).resolve() != path.resolve()
        ):
            raise DiagnosticError("IMPORT_ORIGIN_MISMATCH")
        files.append(dict(path=name, sha256=checksum(path)))
    diagnostic = sorted((repo / "src/nfl_quant/diagnostics/remediation_profiling").glob("*.py"))
    diagnostic += [repo / "scripts/diagnostics/profile_player_identity_remediation.py"]
    return dict(
        head=git(repo, "rev-parse", "HEAD").strip(),
        accepted_head=ACCEPTED_HEAD,
        merged_baseline=MERGED_BASE,
        accepted_sources=files,
        diagnostic_sources=[
            dict(path=p.relative_to(repo).as_posix(), sha256=checksum(p)) for p in diagnostic
        ],
    )


def semantic_compare(actual, expected):
    from nfl_quant.core.players.remediation.discovery_validation import validate_discovery

    validate_discovery(actual)
    validate_discovery(expected)
    keys = sorted((set(actual) | set(expected)) - {"created_at"})
    differences = [k for k in keys if actual.get(k) != expected.get(k)]
    coverage = sorted(
        k
        for k in set(actual["coverage"]) | set(expected["coverage"])
        if actual["coverage"].get(k) != expected["coverage"].get(k)
    )
    return dict(
        semantic_match=not differences,
        differing_surfaces=differences,
        differing_coverage_surfaces=coverage,
        ignored_fields=["created_at"],
        applicable_fingerprints_recomputed=True,
        attribution="MATCH"
        if not differences
        else "DATABASE_DRIFT_OR_INSTRUMENTATION_UNESTABLISHED",
        # Source snapshot bytes are intentionally absent; only its digest can be compared.
        source_snapshot_recomputed=False,
    )


def archive(root):
    root = Path(root).resolve(strict=True)
    inventory = read_json(root / "archive_inventory.json")
    if not isinstance(inventory, list) or len(inventory) != 9:
        raise DiagnosticError("ARCHIVE_INVENTORY_INVALID")
    verified, seen = [], set()
    for item in inventory:
        target = Path(item["Target"]).resolve(strict=True)
        if not target.is_relative_to(root) or target in seen or not target.is_file():
            raise DiagnosticError("ARCHIVE_PATH_INVALID")
        seen.add(target)
        digest = checksum(target)
        if target.stat().st_size != item["Bytes"] or digest != item["SHA256"].lower():
            raise DiagnosticError("ARCHIVE_CHECKSUM_MISMATCH")
        verified.append(dict(path=target.relative_to(root).as_posix(), sha256=digest))
    required = {root / MANIFEST, *(root / name for name in REPORTS)}
    if not required <= seen:
        raise DiagnosticError("ARCHIVE_REQUIRED_INPUT_MISSING")
    reports = [read_json(root / name) for name in REPORTS]
    comparison = semantic_compare(*reports)
    if not comparison["semantic_match"]:
        raise DiagnosticError("ARCHIVE_REPORTS_DIFFER")
    return dict(
        inventory_sha256=checksum(root / "archive_inventory.json"),
        verified=verified,
        report_comparison=comparison,
        source_id=reports[0]["source_id"],
        selections=reports[0]["selections"],
        candidate_filter=reports[0]["candidate_filter"],
    )


def new_output(path, repo, archive_root):
    path = Path(path).resolve()
    if path.is_relative_to(Path(archive_root).resolve()):
        raise DiagnosticError("OUTPUT_INSIDE_ARCHIVE")
    if path.is_relative_to(Path(repo).resolve()):
        result = subprocess.run(
            ["git", "-C", str(repo), "check-ignore", "-q", str(path)],
            capture_output=True,
            check=False,
            timeout=20,
        )
        if result.returncode:
            raise DiagnosticError("OUTPUT_MUST_BE_UNTRACKED_RUNTIME_CONTENT")
    try:
        path.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise DiagnosticError("OUTPUT_EXISTS") from exc
    return path


def inventory(output):
    return [
        dict(path=p.relative_to(output).as_posix(), bytes=p.stat().st_size, sha256=checksum(p))
        for p in sorted(Path(output).rglob("*"))
        if p.is_file() and p.name != "artifact_inventory.json" and not p.name.startswith("_")
    ]
