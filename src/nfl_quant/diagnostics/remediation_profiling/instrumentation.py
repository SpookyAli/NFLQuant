"""Reversible fresh-worker wrappers; never rewrite resolver or canonical hashing."""

from contextlib import ExitStack, contextmanager
from functools import wraps
from unittest.mock import patch


@contextmanager
def instrument(recorder, enabled=True):
    from nfl_quant.core.players.remediation import (
        dependencies,
        discovery,
        evidence,
        repository,
    )
    from nfl_quant.core.players.synchronization import plan, source
    from nfl_quant.ingestion import hashing

    def wrap(function, stage, *, coarse=True, after=None):
        @wraps(function)
        def measured(*args, **kwargs):
            with recorder.stage(stage, coarse=coarse):
                result = function(*args, **kwargs)
                if after is not None:
                    after(result)
                return result

        return measured

    def populations(result):
        for key in ("runs", "rows", "players", "mappings", "crosswalk", "games", "teams"):
            recorder.populations[key] = len(result[key])
        recorder.populations["distinct_selected_gsis"] = len(
            {r["source_player_id"] for r in result["rows"] if r["source_player_id"] is not None}
        )
        recorder.populations["unique_retained_physical_depth_records"] = len(result["crosswalk"])

    def pbp(result):
        recorder.close_batch()
        recorder.populations["pbp"] = dict(
            counts=result["counts"],
            complete=result["complete"],
            diagnostics=result["diagnostics"],
            field_state_evaluations=sum(sum(v.values()) for v in result["field_states"].values()),
            limits=dict(batch_size=2000, max_raw_versions=500000, max_match_references=20000),
        )

    with ExitStack() as stack:
        # LOAD is also needed by minimal mode to distinguish initial/reverse depth queries.
        stack.enter_context(
            patch.object(
                discovery, "load_inputs", wrap(source.load_inputs, "LOAD", after=populations)
            )
        )
        stack.enter_context(
            patch.object(
                dependencies, "inspect_pbp", wrap(dependencies.inspect_pbp, "S19", after=pbp)
            )
        )
        if enabled:
            for module, name, stage, coarse in (
                (discovery, "load_evidence", "S02", True),
                (discovery, "relevant_identity_records", "S03", True),
                (evidence, "relevant_identity_records", "S03", True),
                (discovery, "build_plan", "S13", True),
                (source, "verify_player_stats_raw", "S06", False),
                (source, "adapt_depth_chart", "S10", False),
                (repository, "adapt_depth_chart", "S10", False),
                (discovery, "investigate", "S16", True),
                (discovery, "connected", "S16", False),
                (discovery, "discover_dependencies", "S17", True),
                (discovery, "raw_references", "RAW_ALL", True),
                (discovery, "classify", "S20", False),
                (plan, "normalize_json_value", "S15_NORMALIZE", False),
                (plan, "fingerprint", "S15", True),
                (discovery, "normalize_json_value", "REPORT_NORMALIZE", True),
            ):
                stack.enter_context(
                    patch.object(module, name, wrap(getattr(module, name), stage, coarse=coarse))
                )

            original_hash = plan.build_source_record_hash

            def plan_hash(value):
                stage = (
                    "S14"
                    if set(value) == {"runs", "rows", "crosswalk", "games", "teams"}
                    else "SYNC_HASH"
                )
                with recorder.stage(stage):
                    return original_hash(value)

            stack.enter_context(patch.object(plan, "build_source_record_hash", plan_hash))
            original_digest = discovery.digest

            def report_digest(value):
                if (
                    isinstance(value, dict)
                    and "contract_version" in value
                    and "candidates" in value
                ):
                    with recorder.stage("S21"):
                        return original_digest(value)
                return original_digest(value)

            stack.enter_context(patch.object(discovery, "digest", report_digest))
            # Hashing canonical_json's existing return is observed, never reserialized/copied.
            original_json = hashing.canonical_json

            def serialization(value):
                parent = (
                    "aggregate"
                    if any(f["name"] in {"S14", "SYNC_HASH", "S21"} for f in recorder.stack)
                    else "record_or_other"
                )
                with recorder.stage("JSON_" + parent, coarse=False):
                    result = original_json(value)
                key = "serialized_characters_" + parent
                recorder.populations[key] = recorder.populations.get(key, 0) + len(result)
                return result

            stack.enter_context(patch.object(hashing, "canonical_json", serialization))
        try:
            yield
        finally:
            recorder.close_batch()
