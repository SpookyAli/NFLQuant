"""Exclusive diagnostic output, archive custody and accepted semantic comparisons."""

import importlib
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from .catalog import (
    ACCEPTED_HEAD,
    HISTORICAL_ARCHIVE_INVENTORY_SHA256,
    MANIFEST,
    MERGED_BASE,
    REPORTS,
    SOURCE_FILES,
)


class DiagnosticError(Exception):
    """Fixed safe codes only; never propagate driver exceptions or secret inputs."""


class CustodyFailure(DiagnosticError):
    """Archive or implementation bindings could not be established or changed."""


def diagnostic_digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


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


def _archive(root):
    root = Path(root).resolve(strict=True)
    data = (root / "archive_inventory.json").read_bytes()
    identity = sha256(data).hexdigest()
    if identity != HISTORICAL_ARCHIVE_INVENTORY_SHA256:
        raise CustodyFailure("ARCHIVE_ANCHOR_MISMATCH")
    inventory = json.loads(data.decode("utf-8-sig"))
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
        verified.append(
            dict(path=target.relative_to(root).as_posix(), bytes=item["Bytes"], sha256=digest)
        )
    required = {root / MANIFEST, *(root / name for name in REPORTS)}
    if not required <= seen:
        raise DiagnosticError("ARCHIVE_REQUIRED_INPUT_MISSING")
    reports = [read_json(root / name) for name in REPORTS]
    comparison = semantic_compare(*reports)
    if not comparison["semantic_match"]:
        raise DiagnosticError("ARCHIVE_REPORTS_DIFFER")
    return dict(
        root=str(root),
        inventory_sha256=identity,
        verified=verified,
        report_comparison=comparison,
        source_id=reports[0]["source_id"],
        selections=reports[0]["selections"],
        candidate_filter=reports[0]["candidate_filter"],
    )


def archive(root):
    try:
        return _archive(root)
    except CustodyFailure:
        raise
    except DiagnosticError as exc:
        raise CustodyFailure(*exc.args) from exc
    except Exception as exc:
        raise CustodyFailure("ARCHIVE_CUSTODY_UNVERIFIED") from exc


def capture_custody(repo, archive_root):
    from .safety import no_database

    try:
        with no_database():
            return dict(provenance=provenance(repo), archive=archive(archive_root))
    except CustodyFailure:
        raise
    except Exception as exc:
        raise CustodyFailure("IMPLEMENTATION_CUSTODY_UNVERIFIED") from exc


def compare_custody(actual, expected):
    if actual != expected:
        raise CustodyFailure("INPUT_CUSTODY_MISMATCH")
    return diagnostic_digest(actual)


def verify_implementation_bytes(repo, expected):
    """Verify byte bindings before importing any accepted workload modules in a worker."""
    try:
        repo = Path(repo).resolve(strict=True)
        if [row["path"] for row in expected["accepted_sources"]] != list(SOURCE_FILES):
            raise CustodyFailure("IMPLEMENTATION_POPULATION_CHANGED")
        diagnostic = sorted((repo / "src/nfl_quant/diagnostics/remediation_profiling").glob("*.py"))
        diagnostic += [repo / "scripts/diagnostics/profile_player_identity_remediation.py"]
        if [p.relative_to(repo).as_posix() for p in diagnostic] != [
            row["path"] for row in expected["diagnostic_sources"]
        ]:
            raise CustodyFailure("DIAGNOSTIC_POPULATION_CHANGED")
        for row in expected["accepted_sources"] + expected["diagnostic_sources"]:
            path = (repo / row["path"]).resolve(strict=True)
            if not path.is_relative_to(repo) or checksum(path) != row["sha256"]:
                raise CustodyFailure("IMPLEMENTATION_BYTES_CHANGED")
    except CustodyFailure:
        raise
    except Exception as exc:
        raise CustodyFailure("IMPLEMENTATION_BINDING_UNVERIFIED") from exc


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
        if p.is_file()
        and p != Path(output) / "profiling_summary.json"
        and p != Path(output) / "artifact_inventory.json"
        and not p.name.startswith("_")
    ]


def verify_inventory(output):
    output = Path(output).resolve(strict=True)
    entries = read_json(output / "artifact_inventory.json")
    if not isinstance(entries, list) or not entries or len(entries) > 10000:
        raise CustodyFailure("ARTIFACT_INVENTORY_INVALID")
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"path", "bytes", "sha256"}:
            raise CustodyFailure("ARTIFACT_INVENTORY_INVALID")
        path = output / entry["path"]
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(output) or path.is_symlink() or resolved in seen:
            raise CustodyFailure("ARTIFACT_PATH_INVALID")
        seen.add(resolved)
        if (
            type(entry["bytes"]) is not int
            or entry["bytes"] < 0
            or resolved.stat().st_size != entry["bytes"]
            or checksum(resolved) != entry["sha256"]
        ):
            raise CustodyFailure("ARTIFACT_CHECKSUM_MISMATCH")
    if entries != inventory(output):
        raise CustodyFailure("ARTIFACT_POPULATION_MISMATCH")
    return checksum(output / "artifact_inventory.json")
