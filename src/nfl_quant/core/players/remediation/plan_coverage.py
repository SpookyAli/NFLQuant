"""Offline verification of recorded dependency proofs and RAW-reference accounting."""

from copy import deepcopy

from nfl_quant.ingestion.nflverse.pbp_identity_contract import (
    DERIVED_FIELDS,
    EVENT_FIELDS,
    EXCLUSIONS,
    FIELDS,
    VERSION,
    unexpected_identity_key,
    value_state,
)

from .contracts import SURFACES, digest, ordered
from .dependencies import FUNCTIONAL, RAW_SURFACES
from .evidence import record_identifiers
from .plan_contract import check, exact, integer, sequence, sha, stamp, string, unique
from .reachability import prove_empty_statistics_path

FK_FIELDS = (
    "referencing_schema referencing_table referencing_columns referenced_schema referenced_table "
    "referenced_columns constraint_name constraint_definition constraint_validated"
)
DEPENDENCY_FIELDS = FK_FIELDS + " dependency_id counts coverage_status category dependency_path"
PROOF_FIELDS = (
    "referencing_relation referenced_relation root_identity_scope supporting_dependency_refs "
    "proof_basis limitations"
)
PBP_COUNTERS = (
    "raw_versions_inspected eligible_run_versions noneligible_run_versions "
    "matching_field_occurrences matching_eligible_field_occurrences "
    "matching_noneligible_field_occurrences matching_event_field_occurrences "
    "matching_derived_field_occurrences matching_raw_versions matching_eligible_raw_versions "
    "matching_noneligible_raw_versions matching_distinct_plays"
)
RAW_FIELDS = (
    "surface identifier_namespace coverage_status matching_rows applicable_seasons "
    "eligible_evidence_rows limitations"
)
PBP_FIELDS = (
    "contract_version counts_complete counts field_states top_level_keys "
    "unexpected_identifier_keys "
    "reviewed_exclusions derived_fields source_references matching_evidence_fingerprint "
    "diagnostics complete"
)


def coverage_checked(report):
    coverage = report["coverage"]
    exact(
        coverage,
        "verified_relational_dependencies reviewed_non_relational_surfaces "
        "unresolved_dependency_surfaces raw_identifier_surfaces crosswalk_scope_complete "
        "external_artifacts external_investigation",
    )
    check(type(coverage["crosswalk_scope_complete"]) is bool)
    unique(coverage["unresolved_dependency_surfaces"])
    deps = sequence(coverage["verified_relational_dependencies"])
    inventory = report["evidence_inventory"]
    root = dict(
        player_ids=sorted(
            {r["player_id"] for r in inventory["players"]}
            | {r["player_id"] for r in inventory["aliases"]}
        ),
        alias_ids=sorted(r["player_external_id"] for r in inventory["aliases"]),
    )
    dependency_ids = set()
    for dep in deps:
        status = dep.get("coverage_status")
        exact(
            dep,
            DEPENDENCY_FIELDS + (" " + PROOF_FIELDS if status == "PROVEN_UNREACHABLE" else ""),
            "diagnostic",
        )
        for field in FK_FIELDS.split():
            if field.endswith("columns"):
                unique(dep[field])
                check(bool(dep[field]))
            elif field == "constraint_validated":
                check(type(dep[field]) is bool)
            else:
                string(dep[field])
        check(len(dep["referencing_columns"]) == len(dep["referenced_columns"]))
        sha(dep["dependency_id"])
        check(dep["dependency_id"] not in dependency_ids)
        dependency_ids.add(dep["dependency_id"])
        check(digest({k: dep[k] for k in FK_FIELDS.split()}) == dep["dependency_id"])
        check(status in {"INSPECTED", "UNKNOWN", "UNSUPPORTED", "PROVEN_UNREACHABLE"})
        check(
            dep["category"]
            in {
                "identity_dependency_rows",
                "functional_dependency_rows",
                "alias_dependency_rows",
                "unknown_dependency_rows",
            }
        )
        if dep.get("diagnostic") is not None:
            string(dep["diagnostic"])
        counts = sequence(dep["counts"])
        targets = []
        for count in counts:
            exact(count, "target_id matching_rows")
            integer(count["target_id"], 1)
            integer(count["matching_rows"])
            targets.append(count["target_id"])
        check(len(targets) == len(set(targets)))
        if status == "INSPECTED":
            target = dep["referenced_schema"], dep["referenced_table"]
            check(target in {("core", "player"), ("core", "player_external_id")})
            expected = root["player_ids" if target[1] == "player" else "alias_ids"]
            check(sorted(targets) == expected)
            check(dep["constraint_validated"] and len(dep["referencing_columns"]) == 1)
            check(
                dep["referenced_columns"]
                == ["player_id" if target[1] == "player" else "player_external_id"]
            )
            child = dep["referencing_schema"], dep["referencing_table"]
            category = "unknown_dependency_rows"
            if target[1] == "player_external_id":
                category = "alias_dependency_rows"
            elif child == ("core", "player_external_id"):
                category = "identity_dependency_rows"
            elif child in FUNCTIONAL:
                column = (
                    "qb1_player_id"
                    if child[1] in {"team_game_qb_context", "team_game_pregame_context"}
                    else "player_id"
                )
                if dep["referencing_columns"] == [column]:
                    category = "functional_dependency_rows"
            check(dep["category"] == category)
            if category == "identity_dependency_rows":
                check(
                    all(
                        (
                            c["matching_rows"]
                            == sum(a["player_id"] == c["target_id"] for a in inventory["aliases"])
                        )
                        if coverage["crosswalk_scope_complete"]
                        else (
                            c["matching_rows"]
                            >= sum(a["player_id"] == c["target_id"] for a in inventory["aliases"])
                        )
                        for c in counts
                    )
                )
        paths = sequence(dep["dependency_path"])
        if status == "PROVEN_UNREACHABLE":
            exact(dep["root_identity_scope"], "player_ids alias_ids")
            for values in dep["root_identity_scope"].values():
                unique(values, lambda v: integer(v, 1))
            check(not counts and dep["root_identity_scope"] == root)
            unique(dep["supporting_dependency_refs"], sha)
            string(dep["proof_basis"])
            unique(dep["limitations"])
            for path in paths:
                for name in sequence(path):
                    string(name)
        else:
            check(
                paths
                == [
                    dep["referenced_schema"] + "." + dep["referenced_table"],
                    dep["referencing_schema"] + "." + dep["referencing_table"],
                ]
            )
    replay = deepcopy(deps)
    for dep in replay:
        if dep["coverage_status"] == "PROVEN_UNREACHABLE":
            check(set(dep["supporting_dependency_refs"]) <= dependency_ids)
            dep["coverage_status"] = "UNSUPPORTED"
    prove_empty_statistics_path(
        replay,
        root,
        visibility_verified=not any(
            s.startswith(("row_level_security:", "catalog:", "baseline_fk_missing:"))
            for s in coverage["unresolved_dependency_surfaces"]
        ),
    )
    for original, recomputed in zip(deps, replay, strict=True):
        if original["coverage_status"] == "PROVEN_UNREACHABLE":
            check(original == recomputed)
    reviews = sequence(coverage["reviewed_non_relational_surfaces"])
    check(reviews == inventory["external"]["dependency_review"])
    surfaces = sequence(coverage["raw_identifier_surfaces"])
    expected_surfaces = {f"raw.{table}.{column}" for table, column, *_ in RAW_SURFACES} | {
        "raw.nflverse_pbp.raw_payload"
    }
    check({s["surface"] for s in surfaces} == expected_surfaces and len(surfaces) == 7)
    known_gsis = set(report["candidate_filter"])
    known_gsis.update(a["external_id"] for a in inventory["aliases"] if a["namespace"] == "gsis")
    known_gsis.update(
        r["gsis_id"] for r in inventory["crosswalk"].values() if r["gsis_id"] is not None
    )
    for record in inventory["identity_records"].values():
        known_gsis.update(record_identifiers(record)["gsis"])
    for candidate in report["candidates"]:
        known_gsis.update(candidate["investigated_identifiers"]["gsis"])
    for claim in inventory["external"]["claims"]:
        known_gsis.update(claim["applicable_identifiers"]["gsis"])
    for surface in surfaces:
        if surface["surface"] == "raw.nflverse_pbp.raw_payload":
            pbp_checked(surface)
            check(
                all(ref["identifier_value"] in known_gsis for ref in surface["source_references"])
            )
            if surface["complete"]:
                check(
                    {s["season"] for s in report["selections"]}
                    <= set(surface["applicable_seasons"])
                )
        else:
            exact(surface, RAW_FIELDS)
            check(surface["coverage_status"] in {"INSPECTED", "UNKNOWN"})
            registry = next(r for r in RAW_SURFACES if surface["surface"] == f"raw.{r[0]}.{r[1]}")
            check(surface["identifier_namespace"] == registry[2])
            if surface["coverage_status"] == "INSPECTED":
                integer(surface["matching_rows"])
                integer(surface["eligible_evidence_rows"])
                check(surface["eligible_evidence_rows"] <= surface["matching_rows"])
                unique(surface["applicable_seasons"], integer)
            else:
                check(
                    all(
                        surface[k] is None
                        for k in ("matching_rows", "eligible_evidence_rows", "applicable_seasons")
                    )
                )
        unique(surface["limitations"])
    artifacts = {a["artifact_id"]: a for a in inventory["external"]["artifacts"]}
    seen = set()
    inspected = 0
    for item in sequence(coverage["external_artifacts"]):
        exact(
            item,
            "artifact_id artifact_sha256 coverage_status records_total "
            "records_inspected diagnostic",
        )
        check(item["artifact_id"] in artifacts and item["artifact_id"] not in seen)
        seen.add(item["artifact_id"])
        check(item["artifact_sha256"] == artifacts[item["artifact_id"]]["sha256"])
        integer(item["records_inspected"])
        inspected += item["records_inspected"]
        if item["records_total"] is not None:
            integer(item["records_total"])
            check(item["records_inspected"] <= item["records_total"])
        check(item["coverage_status"] in {"COMPLETE", "INCOMPLETE"})
        if item["coverage_status"] == "COMPLETE":
            check(
                type(item["records_total"]) is int
                and item["records_inspected"] == item["records_total"]
                and item["diagnostic"] is None
            )
        else:
            check(item["diagnostic"] == "EVIDENCE_SCOPE_INCOMPLETE")
    check(seen == set(artifacts))
    complete_hashes = {
        a["artifact_sha256"]
        for a in coverage["external_artifacts"]
        if a["coverage_status"] == "COMPLETE"
    }
    check(
        all(
            r["identity_projection"]["supported"]
            for r in inventory["identity_records"].values()
            if r["artifact_sha256"] in complete_hashes
        )
    )
    investigation = coverage["external_investigation"]
    exact(investigation, "records_scanned matching_records retained_records diagnostics limits")
    for key in ("records_scanned", "matching_records", "retained_records"):
        integer(investigation[key])
    unique(investigation["diagnostics"])
    unique(investigation["limits"])
    check(investigation["records_scanned"] == inspected)
    check(
        investigation["matching_records"]
        <= investigation["retained_records"]
        == len(inventory["identity_records"])
    )


def pbp_checked(surface):
    exact(surface, RAW_FIELDS + " " + PBP_FIELDS)
    check(surface["contract_version"] == VERSION and surface["identifier_namespace"] == "gsis")
    check(type(surface["complete"]) is bool and type(surface["counts_complete"]) is bool)
    check(surface["counts_complete"] is surface["complete"])
    check(surface["coverage_status"] == ("INSPECTED" if surface["complete"] else "UNKNOWN"))
    unique(surface["diagnostics"])
    check(not surface["complete"] or not surface["diagnostics"])
    counts = surface["counts"]
    exact(counts, PBP_COUNTERS)
    for value in counts.values():
        integer(value)
    refs, versions, plays, occurrence_keys = (
        sequence(surface["source_references"]),
        {},
        set(),
        set(),
    )
    field_counts = dict(eligible=0, noneligible=0, event=0, derived=0)
    for ref in refs:
        exact(
            ref,
            "raw_pbp_id source_record_hash ingestion_run_id source_game_id source_play_id "
            "observed_at field_name identifier_namespace identifier_value "
            "field_category run_eligible",
        )
        integer(ref["raw_pbp_id"], 1)
        if ref["ingestion_run_id"] is not None:
            integer(ref["ingestion_run_id"], 1)
        check(type(ref["run_eligible"]) is bool)
        check(not ref["run_eligible"] or ref["ingestion_run_id"] is not None)
        sha(ref["source_record_hash"])
        stamp(ref["observed_at"])
        string(ref["source_game_id"])
        integer(ref["source_play_id"])
        check(ref["field_name"] in FIELDS and ref["identifier_namespace"] == "gsis")
        check(
            value_state(ref["identifier_value"])
            in {"STANDARD_GSIS", "LEGACY_OR_NONSTANDARD_IDENTIFIER"}
        )
        check(
            ref["field_category"] == ("event" if ref["field_name"] in EVENT_FIELDS else "derived")
        )
        key = ref["raw_pbp_id"], ref["field_name"]
        check(key not in occurrence_keys)
        occurrence_keys.add(key)
        provenance = {
            k: ref[k]
            for k in (
                "source_record_hash",
                "ingestion_run_id",
                "source_game_id",
                "source_play_id",
                "observed_at",
                "run_eligible",
            )
        }
        check(ref["raw_pbp_id"] not in versions or versions[ref["raw_pbp_id"]] == provenance)
        versions[ref["raw_pbp_id"]] = provenance
        plays.add((ref["source_game_id"], ref["source_play_id"]))
        field_counts["eligible" if ref["run_eligible"] else "noneligible"] += 1
        field_counts[ref["field_category"]] += 1
    check(surface["matching_evidence_fingerprint"] == digest(ordered(refs)))
    eligible = sum(v["run_eligible"] for v in versions.values())
    check(counts["matching_raw_versions"] == len(versions))
    check(counts["matching_eligible_raw_versions"] == eligible)
    check(counts["matching_noneligible_raw_versions"] == len(versions) - eligible)
    check(counts["matching_distinct_plays"] == len(plays))
    for suffix, value in [
        ("eligible", field_counts["eligible"]),
        ("noneligible", field_counts["noneligible"]),
        ("event", field_counts["event"]),
        ("derived", field_counts["derived"]),
    ]:
        check(counts[f"matching_{suffix}_field_occurrences"] == value)
    check(counts["matching_field_occurrences"] == len(refs))
    check(
        counts["raw_versions_inspected"]
        == counts["eligible_run_versions"] + counts["noneligible_run_versions"]
    )
    check(eligible <= counts["eligible_run_versions"])
    check(len(versions) - eligible <= counts["noneligible_run_versions"])
    if surface["complete"]:
        check(surface["matching_rows"] == len(versions) and type(surface["matching_rows"]) is int)
        check(
            surface["eligible_evidence_rows"] == eligible
            and type(surface["eligible_evidence_rows"]) is int
        )
    else:
        check(surface["matching_rows"] is surface["eligible_evidence_rows"] is None)
    unique(surface["applicable_seasons"], integer)
    for key in (
        "top_level_keys",
        "unexpected_identifier_keys",
        "reviewed_exclusions",
        "derived_fields",
    ):
        unique(surface[key])
    check(surface["derived_fields"] == list(DERIVED_FIELDS))
    check(surface["reviewed_exclusions"] == sorted(EXCLUSIONS))
    check(
        surface["unexpected_identifier_keys"]
        == sorted(k for k in surface["top_level_keys"] if unexpected_identity_key(k))
    )
    check(not surface["complete"] or not surface["unexpected_identifier_keys"])
    check(type(surface["field_states"]) is dict and set(surface["field_states"]) == set(FIELDS))
    for states in surface["field_states"].values():
        check(
            type(states) is dict
            and set(states)
            <= {
                "MISSING",
                "NULL",
                "EMPTY",
                "STANDARD_GSIS",
                "LEGACY_OR_NONSTANDARD_IDENTIFIER",
                "INVALID_TYPE",
                "UNSUPPORTED_COMPLEX_VALUE",
            }
        )
        for value in states.values():
            integer(value)
        check(sum(states.values()) <= counts["raw_versions_inspected"])
        if surface["complete"]:
            check(sum(states.values()) == counts["raw_versions_inspected"])
            check(
                not (
                    set(states) & {"MISSING", "EMPTY", "INVALID_TYPE", "UNSUPPORTED_COMPLEX_VALUE"}
                )
            )
    for name in FIELDS:
        for state in ("STANDARD_GSIS", "LEGACY_OR_NONSTANDARD_IDENTIFIER"):
            check(
                sum(
                    ref["field_name"] == name and value_state(ref["identifier_value"]) == state
                    for ref in refs
                )
                <= surface["field_states"][name].get(state, 0)
            )


def dependency_ready(report):
    """Conservative recorded coverage gate; no claim of fresh database verification."""
    cov = report["coverage"]
    if cov["unresolved_dependency_surfaces"]:
        return False
    reviews = {r["surface"]: r for r in cov["reviewed_non_relational_surfaces"]}
    if set(reviews) != SURFACES or any(
        r["status"] == "unresolved" or r["limitations"] for r in reviews.values()
    ):
        return False
    if any(s["coverage_status"] != "INSPECTED" for s in cov["raw_identifier_surfaces"]):
        return False
    deps = cov["verified_relational_dependencies"]
    present = {
        (d["referencing_schema"], d["referencing_table"])
        for d in deps
        if d["referenced_schema"] == "core" and d["referenced_table"] == "player"
    }
    if not (FUNCTIONAL | {("core", "player_external_id")}) <= present:
        return False
    if not any(d["coverage_status"] == "PROVEN_UNREACHABLE" for d in deps):
        return False
    return all(
        d["coverage_status"] in {"INSPECTED", "PROVEN_UNREACHABLE"}
        and (
            d["category"] != "unknown_dependency_rows"
            or d["coverage_status"] == "PROVEN_UNREACHABLE"
        )
        for d in deps
    )
