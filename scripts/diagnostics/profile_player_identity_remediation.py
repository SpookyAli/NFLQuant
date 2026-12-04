"""Developer-only resource profiling. Default invocation is no-database preflight."""

from nfl_quant.diagnostics.remediation_profiling.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
