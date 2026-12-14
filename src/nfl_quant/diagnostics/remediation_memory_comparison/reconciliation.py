"""Reconcile scalar depth populations and the existing registered PBP coverage contract."""

from types import SimpleNamespace

from nfl_quant.diagnostics.remediation_profiling.artifacts import diagnostic_digest
from nfl_quant.diagnostics.remediation_profiling.metrics import batch_summary

from .contracts import exact, number, require


def populations(depth, stage_report, sql, batch_report, report):
    population = depth["population"]
    exact(population, ("direct_rows", "reverse_rows", "unique_retained_physical_records"))
    for value in population.values():
        require(type(value) is int and value >= 0, "DEPTH_POPULATION_INVALID")
    rows = depth["queries"]
    require(
        population["direct_rows"] == sum(q["rows"] for q in rows[:2])
        and population["reverse_rows"] == sum(q["rows"] for q in rows[2:])
        and population["unique_retained_physical_records"]
        <= population["direct_rows"] + population["reverse_rows"],
        "DEPTH_POPULATION_INCONSISTENT",
    )
    load = stage_report["populations"]
    require(
        all(
            type(load[k]) is int and load[k] >= 0
            for k in (
                "unique_retained_physical_depth_records",
                "crosswalk",
                "distinct_selected_gsis",
            )
        ),
        "DEPTH_LOAD_POPULATION_INVALID",
    )
    require(
        population["unique_retained_physical_records"]
        == load["unique_retained_physical_depth_records"]
        == load["crosswalk"]
        and rows[0]["gsis_seed_count"] == load["distinct_selected_gsis"],
        "DEPTH_LOAD_POPULATION_INCONSISTENT",
    )
    for row in rows:
        label = f"Q_DEPTH_{row['era']}_{row['phase']}"
        require(
            sql[label]["calls"] == 1
            and sql[label]["rows"] == row["rows"]
            and abs(sql[label]["execute_seconds"] - row["execute_seconds"]) < 1e-6
            and 0 <= sql[label]["consume_seconds"] <= row["fetch_seconds"],
            "DEPTH_ROW_ACCOUNTING_INCONSISTENT",
        )
    totals = {}
    for query in sql.values():
        require(
            all(type(query[k]) is int and query[k] >= 0 for k in ("calls", "rows")),
            "SQL_COUNTERS_INVALID",
        )
        for key in ("execute_seconds", "consume_seconds"):
            number(query[key], positive=False)
        values = totals.setdefault(
            query.get("stage", "NOT_MEASURED"),
            dict(calls=0, execute_seconds=0.0, consume_seconds=0.0, rows=0),
        )
        for key in values:
            values[key] += query[key]
    recorded = stage_report["sql_totals_by_stage"]
    require(
        set(totals) == set(recorded)
        and all(
            all(totals[name][k] == recorded[name][k] for k in ("calls", "rows"))
            and all(
                abs(totals[name][k] - recorded[name][k]) < 1e-6
                for k in ("execute_seconds", "consume_seconds")
            )
            for name in totals
        ),
        "SQL_STAGE_TOTALS_INCONSISTENT",
    )

    from nfl_quant.core.players.remediation.pbp_references import (
        BATCH_SIZE,
        MAX_MATCH_REFERENCES,
        MAX_RAW_VERSIONS,
    )
    from nfl_quant.ingestion.nflverse.pbp_identity_contract import FIELDS

    surfaces = report["coverage"]["raw_identifier_surfaces"]
    matches = [s for s in surfaces if s["surface"] == "raw.nflverse_pbp.raw_payload"]
    require(len(matches) == 1, "PBP_COVERAGE_MISSING")
    coverage = matches[0]
    observed = load["pbp"]
    require(
        diagnostic_digest(observed["counts"]) == diagnostic_digest(coverage["counts"])
        and observed["complete"] is coverage["complete"]
        and observed["diagnostics"] == coverage["diagnostics"]
        and observed["limits"]
        == dict(
            batch_size=BATCH_SIZE,
            max_raw_versions=MAX_RAW_VERSIONS,
            max_match_references=MAX_MATCH_REFERENCES,
        )
        and observed["field_state_evaluations"]
        == sum(sum(v.values()) for v in coverage["field_states"].values()),
        "PBP_REPORT_ACCOUNTING_INCONSISTENT",
    )
    batches = batch_report["batches"]
    require(
        batches and batch_report == batch_summary(SimpleNamespace(batches=batches)),
        "PBP_BATCH_SUMMARY_INCONSISTENT",
    )
    require(
        all(
            type(b["rows"]) is int
            and 0 <= b["rows"] <= BATCH_SIZE
            and b["execute_completed"] is True
            and b["consume_completed"] is True
            for b in batches
        ),
        "PBP_BATCH_BOUNDS_INVALID",
    )
    require(
        batches[-1]["rows"] == 0
        and all(b["rows"] > 0 for b in batches[:-1])
        and batch_report["terminal_empty_batch"] is True,
        "PBP_EXHAUSTION_INCONSISTENT",
    )
    for batch in batches:
        for key in ("execute_seconds", "consume_seconds", "python_and_transaction_seconds"):
            number(batch[key], positive=False)
        require(
            abs(
                number(batch["wall_seconds"])
                - sum(
                    batch[k]
                    for k in (
                        "execute_seconds",
                        "consume_seconds",
                        "python_and_transaction_seconds",
                    )
                )
            )
            < 1e-5,
            "PBP_ENVELOPES_INCONSISTENT",
        )
    pbp_sql = sql["Q_PBP_KEYSET"]
    total = sum(b["rows"] for b in batches)
    require(
        pbp_sql["calls"] == len(batches)
        and pbp_sql["rows"] == total
        and total == coverage["counts"]["raw_versions_inspected"] <= MAX_RAW_VERSIONS
        and coverage["counts"]["matching_field_occurrences"]
        == len(coverage["source_references"])
        <= MAX_MATCH_REFERENCES
        and observed["field_state_evaluations"] == len(FIELDS) * total,
        "PBP_ACCOUNTING_INCONSISTENT",
    )
    for key in ("execute_seconds", "consume_seconds"):
        require(
            abs(pbp_sql[key] - sum(b[key] for b in batches)) < 1e-6, "PBP_ACCOUNTING_INCONSISTENT"
        )
    require(
        number(depth["acquisition_seconds"])
        <= number(stage_report["metrics"]["LOAD"]["inclusive_wall_seconds"]),
        "DEPTH_ACQUISITION_INCONSISTENT",
    )
    return dict(
        **population,
        queries=[
            {
                k: q[k]
                for k in (
                    "era",
                    "phase",
                    "rows",
                    "gsis_seed_count",
                    "gsis_seed_digest",
                    "espn_seed_count",
                    "espn_seed_digest",
                )
            }
            for q in rows
        ],
    )
