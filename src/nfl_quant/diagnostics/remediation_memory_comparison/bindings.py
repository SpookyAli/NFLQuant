"""Closed byte/Git/checkout bindings, independent of caller-supplied commit labels."""

import importlib.metadata
import os
import platform
import subprocess
import sys
from functools import lru_cache
from hashlib import sha1, sha256
from pathlib import Path

from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    archive,
    checksum,
    diagnostic_digest,
)
from nfl_quant.diagnostics.remediation_profiling.safety import no_database

from .contracts import (
    ACCEPTANCE_RECEIPT_SHA,
    ACCEPTANCE_SHA,
    BASE,
    CANDIDATE_SHA,
    HISTORICAL_SHA,
    LIVE_LIMITS,
    MANIFEST,
    ORIGINAL_BLOB,
    ORIGINAL_SHA,
    PATCH_SHA,
    PROTOCOL,
    SOURCE,
    SYNTHETIC_LIMITS,
    exact,
    require,
)
from .contracts import load_json as read_json

PACKAGE = "src/nfl_quant/diagnostics/remediation_memory_comparison"
LEGACY = "src/nfl_quant/diagnostics/remediation_profiling"
CLI = "scripts/diagnostics/benchmark_player_identity_remediation_memory.py"
ENTRYPOINTS = (
    "scripts/core/sync_player_identities.py",
    "scripts/core/discover_player_identity_remediation.py",
    "pyproject.toml",
)
MODULES = (
    "__init__.py",
    "contracts.py",
    "bindings.py",
    "proxy.py",
    "instrumentation.py",
    "synthetic.py",
    "supervisor.py",
    "worker.py",
    "receipts.py",
    "cli.py",
    "campaign.py",
    "authority.py",
    "environment.py",
    "reconciliation.py",
)


@lru_cache(maxsize=128)
def committed_file(root, commit, name):
    return git(root, "show", f"{commit}:{name}")


def git(root, *args):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        timeout=30,
        env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
    )
    require(result.returncode == 0, "GIT_IDENTITY_UNVERIFIED")
    return result.stdout


def blob(data):
    return sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


@lru_cache(maxsize=16)
def committed(root, commit):
    require(
        isinstance(commit, str)
        and len(commit) == 40
        and all(c in "0123456789abcdef" for c in commit),
        "INVALID_COMMIT",
    )
    require(
        git(root, "rev-parse", commit + "^{commit}").decode().strip() == commit, "COMMIT_MISMATCH"
    )
    tree = git(root, "rev-parse", commit + "^{tree}").decode().strip()
    paths = (
        git(
            root,
            "ls-tree",
            "-r",
            "--name-only",
            commit,
            "src/nfl_quant",
            "scripts",
            "pyproject.toml",
        )
        .decode()
        .splitlines()
    )
    selected = [
        p
        for p in paths
        if (p.startswith("src/nfl_quant/") and not p.startswith("src/nfl_quant/diagnostics/"))
        or p in ENTRYPOINTS
    ]
    # One batch, immutable Git objects, no working-tree or network mutations.
    process = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch"],
        input="".join(f"{commit}:{p}\n" for p in selected).encode(),
        capture_output=True,
        timeout=30,
        check=True,
        env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
    )
    data, position, contents = process.stdout, 0, {}
    for p in selected:
        end = data.index(b"\n", position)
        identity, kind, size = data[position:end].decode().split()
        require(kind == "blob", "NON_BLOB_SOURCE")
        start = end + 1
        value = data[start : start + int(size)]
        require(blob(value) == identity, "GIT_BLOB_MISMATCH")
        contents[p] = value
        position = start + int(size) + 1
    return tree, contents


def environment():
    from .environment import identity

    return dict(
        local_identity=identity(),
        python=platform.python_version(),
        platform=platform.system(),
        dependencies={
            n: importlib.metadata.version(n)
            for n in (
                "SQLAlchemy",
                "psycopg",
                "pydantic",
                "pydantic-settings",
                "nflreadpy",
                "numpy",
                "scikit-learn",
                "joblib",
            )
        },
    )


def file_inventory(root, names):
    entries = []
    for name in sorted(names):
        p = root / name
        require(
            p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),
            "SOURCE_PATH_INVALID",
        )
        data = p.read_bytes()
        entries.append(
            dict(
                path=name,
                bytes=len(data),
                sha256=sha256(data).hexdigest(),
                git_blob=blob(data.replace(b"\r\n", b"\n")),
            )
        )
    return entries


def production_names(root):
    directory = root / "src/nfl_quant"
    return sorted(
        [
            p.relative_to(root).as_posix()
            for p in directory.rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.suffix not in (".pyc", ".pyo")
            and not p.relative_to(directory).as_posix().startswith("diagnostics/")
        ]
        + list(ENTRYPOINTS)
    )


def diagnostic_names(root):
    expected = [f"{PACKAGE}/{n}" for n in MODULES] + [CLI]
    expected += [p.relative_to(root).as_posix() for p in sorted((root / LEGACY).glob("*.py"))]
    expected += [
        "src/nfl_quant/diagnostics/__init__.py",
        "src/nfl_quant/diagnostics/pbp_game_coverage.py",
        "scripts/diagnostics/profile_player_identity_remediation.py",
    ]
    actual = sorted(
        p.relative_to(root).as_posix()
        for p in (root / PACKAGE).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")
    )
    require(actual == sorted(f"{PACKAGE}/{n}" for n in MODULES), "DIAGNOSTIC_POPULATION_MISMATCH")
    all_diagnostics = sorted(
        p.relative_to(root).as_posix()
        for p in (root / "src/nfl_quant/diagnostics").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")
    )
    require(
        all_diagnostics == sorted(n for n in expected if n.startswith("src/")),
        "DIAGNOSTIC_POPULATION_MISMATCH",
    )
    legacy_names = git(root, "ls-tree", "-r", "--name-only", BASE, LEGACY).decode().splitlines()
    require(
        sorted(p.relative_to(root).as_posix() for p in (root / LEGACY).glob("*.py"))
        == sorted(legacy_names),
        "LEGACY_POPULATION_CHANGED",
    )
    for name in legacy_names + [
        "src/nfl_quant/diagnostics/pbp_game_coverage.py",
        "scripts/diagnostics/profile_player_identity_remediation.py",
    ]:
        require(
            (root / name).read_bytes().replace(b"\r\n", b"\n")
            == committed_file(str(root), BASE, name),
            "LEGACY_BYTES_CHANGED",
        )
    return sorted(expected)


def archives(record):
    exact(
        record,
        (
            "historical_root",
            "historical_sha256",
            "acceptance_root",
            "acceptance_sha256",
            "acceptance_receipt_sha256",
        ),
    )
    require(
        record["historical_sha256"] == HISTORICAL_SHA
        and record["acceptance_sha256"] == ACCEPTANCE_SHA
        and record["acceptance_receipt_sha256"] == ACCEPTANCE_RECEIPT_SHA,
        "ARCHIVE_IDENTITY_MISMATCH",
    )
    historical = archive(Path(record["historical_root"]))
    root = Path(record["acceptance_root"]).resolve(strict=True)
    require(
        checksum(root / "acceptance_inventory.json") == ACCEPTANCE_SHA
        and checksum(root / "offline_acceptance.json") == ACCEPTANCE_RECEIPT_SHA,
        "ARCHIVE_IDENTITY_MISMATCH",
    )
    entries = read_json(root / "acceptance_inventory.json")
    require(len(entries) == 33, "ACCEPTANCE_POPULATION_MISMATCH")
    seen = set()
    for e in entries:
        exact(e, ("path", "bytes", "sha256"))
        p = root / e["path"]
        require(
            not p.is_symlink()
            and p.resolve(strict=True).is_relative_to(root)
            and e["path"] not in seen,
            "ARCHIVE_PATH_INVALID",
        )
        seen.add(e["path"])
        require(
            type(e["bytes"]) is int
            and p.stat().st_size == e["bytes"]
            and checksum(p) == e["sha256"],
            "ARCHIVE_BYTES_CHANGED",
        )
    require(
        seen
        == {
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and p != root / "acceptance_inventory.json"
        },
        "ACCEPTANCE_POPULATION_MISMATCH",
    )
    return historical


def arm_binding(root, arm, *, production_commit, diagnostic_commit, synthetic):
    root = Path(root).resolve(strict=True)
    if arm == "original":
        require(production_commit == BASE, "ORIGINAL_COMMIT_CHANGED")
    require(
        Path(git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve() == root,
        "EXECUTION_ROOT_MISMATCH",
    )
    head = git(root, "rev-parse", "HEAD").decode().strip()
    base_tree, original = committed(str(root), BASE)
    require(
        blob(original[SOURCE]) == ORIGINAL_BLOB
        and sha256(original[SOURCE]).hexdigest() == ORIGINAL_SHA,
        "ORIGINAL_BINDING_MISMATCH",
    )
    require(production_names(root) == sorted(original), "PRODUCTION_POPULATION_MISMATCH")
    actual = file_inventory(root, original)
    expected_sha = ORIGINAL_SHA if arm == "original" else CANDIDATE_SHA
    require(checksum(root / SOURCE) == expected_sha, "REVIEWED_SOURCE_CHANGED")
    for entry in actual:
        expected = original[entry["path"]]
        if entry["path"] == SOURCE and arm == "candidate":
            require(
                sha256((root / SOURCE).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                == CANDIDATE_SHA,
                "CANDIDATE_BINDING_MISMATCH",
            )
        else:
            require(entry["git_blob"] == blob(expected), "UNAUTHORIZED_PRODUCTION_DELTA")
    if production_commit is None:
        require(synthetic and arm == "candidate", "UNRESOLVED_PRODUCTION_COMMIT")
        production_tree = None
    else:
        production_tree, production = committed(str(root), production_commit)
        require(set(production) == set(original), "PRODUCTION_POPULATION_MISMATCH")
        for name, data in production.items():
            require(
                sha256(data).hexdigest() == CANDIDATE_SHA
                if name == SOURCE and arm == "candidate"
                else data == original[name],
                "PRODUCTION_COMMIT_MISMATCH",
            )
    if arm == "candidate":
        require(
            sha256(git(root, "diff", "--no-ext-diff", "--no-color", BASE, "--", SOURCE)).hexdigest()
            == PATCH_SHA,
            "REVIEWED_PATCH_CHANGED",
        )
    diagnostics = file_inventory(root, diagnostic_names(root))
    diagnostic_tree = None
    if diagnostic_commit is not None:
        require(
            isinstance(diagnostic_commit, str)
            and len(diagnostic_commit) == 40
            and all(c in "0123456789abcdef" for c in diagnostic_commit),
            "INVALID_DIAGNOSTIC_COMMIT",
        )
        diagnostic_tree = git(root, "rev-parse", diagnostic_commit + "^{tree}").decode().strip()
        for e in diagnostics:
            require(
                blob(git(root, "show", f"{diagnostic_commit}:{e['path']}")) == e["git_blob"],
                "DIAGNOSTIC_COMMIT_MISMATCH",
            )
    else:
        require(synthetic, "UNRESOLVED_DIAGNOSTIC_COMMIT")
    if not synthetic:
        require(
            not git(root, "status", "--porcelain", "--untracked-files=all").strip(),
            "EXECUTION_CHECKOUT_DIRTY",
        )
        for e in actual + diagnostics:
            require(
                blob(git(root, "show", f"{head}:{e['path']}")) == e["git_blob"],
                "EXECUTION_COMMIT_MISMATCH",
            )
    return dict(
        root=str(root),
        execution_commit=head,
        execution_tree=git(root, "rev-parse", "HEAD^{tree}").decode().strip(),
        production_commit=production_commit,
        production_tree=production_tree,
        diagnostic_commit=diagnostic_commit,
        diagnostic_tree=diagnostic_tree,
        baseline_tree=base_tree,
        production=actual,
        diagnostics=diagnostics,
    )


def make_manifest(
    original_root,
    candidate_root,
    historical_root,
    acceptance_root,
    *,
    purpose="synthetic",
    mode="minimal",
    commits=None,
    depth_rows=0,
    espn=None,
    settings_root=None,
):
    require(purpose in ("synthetic", "live") and mode in ("minimal", "detailed"), "INVALID_MODE")
    require(purpose == "synthetic" or settings_root is not None, "LIVE_SETTINGS_ROOT_REQUIRED")
    commits = commits or dict(original=BASE, candidate=None, diagnostic=None)
    bindings = {
        arm: arm_binding(
            root,
            arm,
            production_commit=commits[arm],
            diagnostic_commit=commits["diagnostic"],
            synthetic=purpose == "synthetic",
        )
        for arm, root in (("original", original_root), ("candidate", candidate_root))
    }
    ar = dict(
        historical_root=str(Path(historical_root).resolve()),
        historical_sha256=HISTORICAL_SHA,
        acceptance_root=str(Path(acceptance_root).resolve()),
        acceptance_sha256=ACCEPTANCE_SHA,
        acceptance_receipt_sha256=ACCEPTANCE_RECEIPT_SHA,
    )
    with no_database():
        historical = archives(ar)
    scope = (
        dict(
            source_id=99,
            selections=[dict(season=2030, ingestion_run_id=9001)],
            candidate_filter=["00-9999999"],
        )
        if purpose == "synthetic"
        else {k: historical[k] for k in ("source_id", "selections", "candidate_filter")}
    )
    manifest = dict(
        contract=MANIFEST,
        purpose=purpose,
        mode=mode,
        settings_root=str(Path(settings_root or candidate_root).resolve(strict=True)),
        arms=bindings,
        archives=ar,
        scope=scope,
        environment=environment(),
        limits=SYNTHETIC_LIMITS if purpose == "synthetic" else LIVE_LIMITS,
        protocol=PROTOCOL,
        permitted_delta=dict(
            path=SOURCE,
            original_sha256=ORIGINAL_SHA,
            candidate_sha256=CANDIDATE_SHA,
            original_blob=ORIGINAL_BLOB,
            patch_sha256=PATCH_SHA,
        ),
        synthetic_fixture=dict(depth_rows=depth_rows, espn=espn)
        if purpose == "synthetic"
        else None,
    )
    validate(manifest)
    return manifest


def validate(manifest):
    exact(
        manifest,
        (
            "contract",
            "purpose",
            "mode",
            "settings_root",
            "arms",
            "archives",
            "scope",
            "environment",
            "limits",
            "protocol",
            "permitted_delta",
            "synthetic_fixture",
        ),
    )
    require(
        manifest["contract"] == MANIFEST
        and manifest["purpose"] in ("synthetic", "live")
        and manifest["mode"] in ("minimal", "detailed"),
        "INVALID_MODE",
    )
    require(
        diagnostic_digest(manifest["protocol"]) == diagnostic_digest(PROTOCOL), "PROTOCOL_CHANGED"
    )
    require(
        isinstance(manifest["settings_root"], str)
        and str(Path(manifest["settings_root"]).resolve(strict=True)) == manifest["settings_root"],
        "SETTINGS_ROOT_CHANGED",
    )
    synthetic = manifest["purpose"] == "synthetic"
    require(
        diagnostic_digest(manifest["limits"])
        == diagnostic_digest(SYNTHETIC_LIMITS if synthetic else LIVE_LIMITS),
        "RESOURCE_CONFIGURATION_CHANGED",
    )
    require(manifest["environment"] == environment(), "ENVIRONMENT_CHANGED")
    require(
        manifest["permitted_delta"]
        == dict(
            path=SOURCE,
            original_sha256=ORIGINAL_SHA,
            candidate_sha256=CANDIDATE_SHA,
            original_blob=ORIGINAL_BLOB,
            patch_sha256=PATCH_SHA,
        ),
        "UNAUTHORIZED_PRODUCTION_DELTA",
    )
    exact(manifest["arms"], ("original", "candidate"))
    for arm, binding in manifest["arms"].items():
        actual = arm_binding(
            binding["root"],
            arm,
            production_commit=binding["production_commit"],
            diagnostic_commit=binding["diagnostic_commit"],
            synthetic=synthetic,
        )
        require(
            diagnostic_digest(binding) == diagnostic_digest(actual),
            "SOURCE_OR_CHECKOUT_BINDING_CHANGED",
        )
    require(
        [(e["path"], e["git_blob"]) for e in manifest["arms"]["original"]["diagnostics"]]
        == [(e["path"], e["git_blob"]) for e in manifest["arms"]["candidate"]["diagnostics"]],
        "DIAGNOSTIC_IMPLEMENTATIONS_DIFFER",
    )
    with no_database():
        historical = archives(manifest["archives"])
    expected_scope = (
        dict(
            source_id=99,
            selections=[dict(season=2030, ingestion_run_id=9001)],
            candidate_filter=["00-9999999"],
        )
        if synthetic
        else {k: historical[k] for k in ("source_id", "selections", "candidate_filter")}
    )
    require(
        diagnostic_digest(manifest["scope"]) == diagnostic_digest(expected_scope), "SCOPE_CHANGED"
    )
    if synthetic:
        fixture = manifest["synthetic_fixture"]
        exact(fixture, ("depth_rows", "espn"))
        require(
            type(fixture["depth_rows"]) is int
            and 0 <= fixture["depth_rows"] <= 4001
            and fixture["espn"] in (None, "123"),
            "INVALID_SYNTHETIC_FIXTURE",
        )
    else:
        require(manifest["synthetic_fixture"] is None, "SYNTHETIC_LIVE_CONFUSION")
    return diagnostic_digest(manifest)


def import_origins(manifest, arm):
    root = Path(manifest["arms"][arm]["root"])
    allowed = {
        e["path"]
        for e in manifest["arms"][arm]["production"] + manifest["arms"][arm]["diagnostics"]
    }
    origins = {}
    for name, module in list(sys.modules.items()):
        if not (name == "nfl_quant" or name.startswith("nfl_quant.")):
            continue
        path = getattr(module, "__file__", None)
        require(
            path is not None and Path(path).resolve().is_relative_to(root), "IMPORT_ORIGIN_MISMATCH"
        )
        relative = Path(path).resolve().relative_to(root).as_posix()
        expected = "src/" + name.replace(".", "/")
        require(
            relative in allowed and relative in (expected + ".py", expected + "/__init__.py"),
            "IMPORT_ORIGIN_MISMATCH",
        )
        origins[name] = relative
    return origins
