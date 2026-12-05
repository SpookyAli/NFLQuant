"""Same legacy timing mode in both arms; observe existing fingerprints only."""

from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from nfl_quant.diagnostics.remediation_profiling.instrumentation import instrument as legacy


@contextmanager
def instrument(recorder, engine, *, detailed):
    from nfl_quant.core.players.remediation import discovery
    from nfl_quant.core.players.synchronization import source

    fingerprints = {}
    with ExitStack() as stack:
        stack.enter_context(legacy(recorder, enabled=detailed))
        build = discovery.build_plan

        def observe(*args, **kwargs):
            result = build(*args, **kwargs)
            fingerprints.update(
                snapshot_fingerprint=result["snapshot_fingerprint"],
                plan_fingerprint=result["plan_fingerprint"],
                source_rows=result["counts"]["source_rows"],
                candidate_count=len(result["candidates"]),
            )
            return result

        stack.enter_context(patch.object(discovery, "build_plan", observe))
        if engine.arm == "candidate":
            close = source._close_depth_result

            def closing(result, cursor, primary=None):
                metric = result.metric
                metric["cursor_close_attempts"] += cursor is not None
                notes = len(getattr(primary, "__notes__", []))
                try:
                    return close(result, cursor, primary)
                except BaseException:
                    metric["failure"] = "CLEANUP_FAILED"
                    raise
                finally:
                    if primary is not None and len(getattr(primary, "__notes__", [])) > notes:
                        metric["failure"] = "CLEANUP_FAILED"
                    if cursor is not None and cursor.closed is not True:
                        metric["failure"] = "CURSOR_CLOSE_UNVERIFIED"

            stack.enter_context(patch.object(source, "_close_depth_result", closing))
        yield fingerprints
