"""Portable regression tests for QA routing and the declared Python grammar floor."""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEGACY = "tests/diagnostics/remediation_profiling"
COMPARATIVE = "tests/diagnostics/remediation_memory_comparison"


@pytest.mark.parametrize("minor", [12, 13])
def test_environment_parses_at_declared_python_floor(minor):
    source = ROOT / "src/nfl_quant/diagnostics/remediation_memory_comparison/environment.py"
    ast.parse(source.read_bytes(), filename=str(source), feature_version=(3, minor))


@pytest.fixture
def isolated_suite(tmp_path):
    (tmp_path / "conftest.py").write_bytes((ROOT / "conftest.py").read_bytes())
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
    files = {
        "tests/test_standard.py": "def test_standard():\n    assert True\n",
        f"{LEGACY}/test_original.py": "raise RuntimeError('legacy must not be collected')\n",
        f"{COMPARATIVE}/test_bound.py": (
            "from pathlib import Path\n\n"
            "def test_bound():\n"
            "    assert Path('required-evidence.json').is_file(), 'missing evidence'\n"
        ),
    }
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return tmp_path


def run_pytest(root, *args):
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        env.pop(name, None)
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--confcutdir",
            str(root),
            *args,
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize("args", [(), ("tests",), (".",)])
def test_standard_qa_excludes_specialized_suites_before_collection(isolated_suite, args):
    result = run_pytest(isolated_suite, *args)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert "QA scope: standard" in result.stdout


@pytest.mark.parametrize("target", [LEGACY, f"{LEGACY}/test_original.py"])
def test_explicit_legacy_selection_requires_original_checkout(isolated_suite, target):
    result = run_pytest(isolated_suite, target)
    assert result.returncode == 4, result.stdout + result.stderr
    assert "Original-bound profiler QA must run" in result.stderr


@pytest.mark.parametrize("target", [COMPARATIVE, f"{COMPARATIVE}/test_bound.py::test_bound"])
def test_explicit_comparative_does_not_skip_missing_evidence(isolated_suite, target):
    result = run_pytest(isolated_suite, target)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "missing evidence" in result.stdout
    assert "1 failed" in result.stdout
    assert "QA scope: explicit comparative" in result.stdout
    (isolated_suite / "required-evidence.json").write_text("{}", encoding="utf-8")
    result = run_pytest(isolated_suite, target)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_mixed_scope_requires_separate_invocation(isolated_suite):
    result = run_pytest(isolated_suite, "tests/test_standard.py", COMPARATIVE)
    assert result.returncode == 4, result.stdout + result.stderr
    assert "Run comparative QA separately" in result.stderr
