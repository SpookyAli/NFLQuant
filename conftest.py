"""Select standard or explicitly requested evidence-bound QA without changing legacy tests."""

from pathlib import Path

import pytest

_LEGACY = Path("tests/diagnostics/remediation_profiling")
_COMPARATIVE = Path("tests/diagnostics/remediation_memory_comparison")


def _category(config, path):
    path = path.resolve()
    if path.is_relative_to(config.rootpath / _LEGACY):
        return "original-bound"
    if path.is_relative_to(config.rootpath / _COMPARATIVE):
        return "comparative"
    return "standard"


def _scope(config):
    categories = {
        _category(config, config.invocation_params.dir / arg.split("::", 1)[0])
        for arg in config.args
    }
    if "original-bound" in categories:
        raise pytest.UsageError(
            "Original-bound profiler QA must run in the isolated BASE checkout "
            "(5237d85045a4138764ed06fc67b3eaa6aa67ca26), not the candidate. "
            "See docs/player_identity_remediation_memory_comparison_v1.md."
        )
    if "comparative" in categories and categories != {"comparative"}:
        raise pytest.UsageError("Run comparative QA separately with explicit comparative paths.")
    return "comparative" if categories == {"comparative"} else "standard"


def pytest_configure(config):
    _scope(config)


def pytest_ignore_collect(collection_path, config):
    if _scope(config) == "standard" and _category(config, collection_path) != "standard":
        return True
    return None


def pytest_collection_modifyitems(config, items):
    # Fail closed if explicit collection or another plugin bypasses directory filtering.
    scope = _scope(config)
    if any(_category(config, item.path) != scope for item in items):
        raise pytest.UsageError("QA scope mismatch: no tests were silently deselected.")


def pytest_terminal_summary(terminalreporter, config):
    if _scope(config) == "standard":
        terminalreporter.write_line(
            "QA scope: standard; original-bound and evidence-bound comparative suites "
            "are separate and were not executed."
        )
    else:
        terminalreporter.write_line(
            "QA scope: explicit comparative; evidence-dependent tests require their pinned inputs."
        )
