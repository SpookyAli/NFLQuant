"""Bounded keyset inspection of immutable PBP versions; no ingestion or attribution."""

from collections import Counter

from sqlalchemy import String, bindparam, text

from nfl_quant.ingestion.nflverse.pbp_identity_contract import (
    DERIVED_FIELDS,
    EVENT_FIELDS,
    EXCLUSIONS,
    FIELDS,
    VERSION,
    unexpected_identity_key,
    value_state,
)

from .contracts import digest, ordered

BATCH_SIZE = 2000
MAX_RAW_VERSIONS = 500000
MAX_MATCH_REFERENCES = 20000
SCAN_SQL = text("""
SELECT d.raw_pbp_id, d.source_record_hash, d.ingestion_run_id, d.source_game_id,
       d.source_play_id, d.season, d.week, d.observed_at,
       jsonb_typeof(d.raw_payload) AS payload_type,
       i.identifier_values, i.top_level_keys, i.complex_keys,
       (r.source_id=d.source_id AND r.dataset_name='pbp' AND r.status='succeeded'
        AND r.started_at IS NOT NULL AND r.finished_at IS NOT NULL
        AND r.finished_at >= r.started_at) AS eligible_run
FROM raw.nflverse_pbp d LEFT JOIN meta.ingestion_run r USING (ingestion_run_id)
LEFT JOIN LATERAL (
  SELECT jsonb_object_agg(k.key, CASE jsonb_typeof(k.value)
           WHEN 'array' THEN '[]'::jsonb WHEN 'object' THEN '{}'::jsonb ELSE k.value END)
           FILTER (WHERE k.key IN :fields) AS identifier_values,
         array_agg(k.key ORDER BY k.key) AS top_level_keys,
         array_agg(k.key ORDER BY k.key) FILTER
           (WHERE jsonb_typeof(k.value) IN ('array','object')) AS complex_keys
  FROM jsonb_each(CASE WHEN jsonb_typeof(d.raw_payload)='object'
                      THEN d.raw_payload ELSE '{}'::jsonb END) k
) i ON true
WHERE d.source_id=:source_id AND d.raw_pbp_id>:after
ORDER BY d.raw_pbp_id LIMIT :batch_size
""").bindparams(bindparam("fields", type_=String(), expanding=True))


def inspect_pbp(connection, source_id, identifiers, required_seasons=()):
    counts = Counter()
    fields = {name: Counter() for name in FIELDS}
    keys, seasons, diagnostics, refs, versions, plays = set(), set(), set(), [], set(), set()
    eligible_versions, noneligible_versions = set(), set()
    after, complete = 0, True
    try:
        while True:
            with connection.begin_nested():
                batch = (
                    connection.execute(
                        SCAN_SQL,
                        dict(
                            source_id=source_id,
                            after=after,
                            fields=list(FIELDS),
                            batch_size=BATCH_SIZE,
                        ),
                    )
                    .mappings()
                    .fetchmany(BATCH_SIZE)
                )
            if not batch:
                break
            for row in batch:
                if counts["raw_versions_inspected"] >= MAX_RAW_VERSIONS:
                    diagnostics.add("PBP_RESOURCE_LIMIT")
                    complete = False
                    break
                if row["raw_pbp_id"] <= after:
                    raise ValueError("Non-monotonic PBP keyset")
                after = row["raw_pbp_id"]
                counts["raw_versions_inspected"] += 1
                seasons.add(row["season"])
                run_eligible = row["eligible_run"] is True
                counts["eligible_run_versions" if run_eligible else "noneligible_run_versions"] += 1
                if row["payload_type"] != "object":
                    diagnostics.add("PBP_NON_OBJECT_PAYLOAD")
                keys.update(row["top_level_keys"] or [])
                if row["complex_keys"]:
                    diagnostics.add("PBP_COMPLEX_STRUCTURE")
                values = row["identifier_values"] or {}
                for name in FIELDS:
                    state = value_state(values[name]) if name in values else "MISSING"
                    fields[name][state] += 1
                    value = values.get(name)
                    if state in {"MISSING", "EMPTY", "INVALID_TYPE", "UNSUPPORTED_COMPLEX_VALUE"}:
                        diagnostics.add("PBP_" + state)
                    if state == "LEGACY_OR_NONSTANDARD_IDENTIFIER" and value not in identifiers:
                        diagnostics.add("PBP_UNREVIEWED_NONSTANDARD_IDENTIFIER")
                    if (
                        state not in {"STANDARD_GSIS", "LEGACY_OR_NONSTANDARD_IDENTIFIER"}
                        or value not in identifiers
                    ):
                        continue
                    if len(refs) >= MAX_MATCH_REFERENCES:
                        diagnostics.add("PBP_REFERENCE_LIMIT")
                        complete = False
                        break
                    refs.append(
                        dict(
                            {
                                k: row[k]
                                for k in (
                                    "raw_pbp_id",
                                    "source_record_hash",
                                    "ingestion_run_id",
                                    "source_game_id",
                                    "source_play_id",
                                    "observed_at",
                                )
                            },
                            field_name=name,
                            identifier_namespace="gsis",
                            identifier_value=value,
                            field_category="event" if name in EVENT_FIELDS else "derived",
                            run_eligible=run_eligible,
                        )
                    )
                    counts["matching_field_occurrences"] += 1
                    counts[
                        "matching_eligible_field_occurrences"
                        if run_eligible
                        else "matching_noneligible_field_occurrences"
                    ] += 1
                    counts[
                        "matching_event_field_occurrences"
                        if name in EVENT_FIELDS
                        else "matching_derived_field_occurrences"
                    ] += 1
                    versions.add(row["raw_pbp_id"])
                    (eligible_versions if run_eligible else noneligible_versions).add(
                        row["raw_pbp_id"]
                    )
                    plays.add((row["source_game_id"], row["source_play_id"]))
                if not complete:
                    break
            if not complete:
                break
    except Exception:
        diagnostics.add("PBP_QUERY_FAILED")
        complete = False
    unknown = sorted(k for k in keys if unexpected_identity_key(k))
    if unknown:
        diagnostics.add("PBP_SCHEMA_DRIFT")
    if not set(required_seasons) <= seasons:
        diagnostics.add("PBP_REQUIRED_SEASON_MISSING")
    if diagnostics:
        complete = False
    return dict(
        surface="raw.nflverse_pbp.raw_payload",
        identifier_namespace="gsis",
        contract_version=VERSION,
        coverage_status="INSPECTED" if complete else "UNKNOWN",
        matching_rows=len(versions) if complete else None,
        applicable_seasons=sorted(seasons),
        eligible_evidence_rows=len(eligible_versions) if complete else None,
        counts_complete=complete,
        counts={
            **{
                k: counts[k]
                for k in (
                    "raw_versions_inspected",
                    "eligible_run_versions",
                    "noneligible_run_versions",
                    "matching_field_occurrences",
                    "matching_eligible_field_occurrences",
                    "matching_noneligible_field_occurrences",
                    "matching_event_field_occurrences",
                    "matching_derived_field_occurrences",
                )
            },
            "matching_raw_versions": len(versions),
            "matching_eligible_raw_versions": len(eligible_versions),
            "matching_noneligible_raw_versions": len(noneligible_versions),
            "matching_distinct_plays": len(plays),
        },
        field_states={k: dict(v) for k, v in fields.items()},
        top_level_keys=sorted(keys),
        unexpected_identifier_keys=unknown,
        reviewed_exclusions=sorted(EXCLUSIONS),
        derived_fields=list(DERIVED_FIELDS),
        source_references=ordered(refs),
        matching_evidence_fingerprint=digest(ordered(refs)),
        diagnostics=sorted(diagnostics),
        complete=complete,
        limitations=[
            "Top-level registered GSIS reference surface only; no nested coverage, ESPN "
            "mapping, participation, statistical attribution or per-record hash verification."
        ],
    )
