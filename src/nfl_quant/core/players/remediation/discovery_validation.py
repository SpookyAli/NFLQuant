"""Strict compact Discovery V1 validation; no source retrieval or database access."""

from copy import deepcopy

from nfl_quant.core.players.synchronization.plan import GSIS

from .classification import classify
from .contracts import DIAGNOSTICS, DISCOVERY, RESOLVER, canonical_json, digest
from .crosswalk import connected
from .evidence import record_identifiers, relevant_identity_records
from .plan_contract import (
    CANDIDATE_FIELDS,
    MAPPING,
    MAX_CANDIDATES,
    MAX_EXPANDED_IDENTITY_BYTES,
    REPORT_FIELDS,
    PlanValidationError,
    check,
    exact,
    ids,
    integer,
    json_value,
    sequence,
    sha,
    stamp,
    string,
    unique,
)
from .plan_coverage import coverage_checked, dependency_ready
from .plan_evidence import evidence_checked


def validate_discovery(report):
    """Return an isolated validated report; blocked/incomplete reports remain valid data."""
    try:
        json_value(report)
        return _validate(deepcopy(report))
    except PlanValidationError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as exc:
        raise PlanValidationError("INVALID_DISCOVERY") from exc


def _validate(report):
    exact(report, REPORT_FIELDS)
    check(report["contract_version"] == DISCOVERY and report["resolver_version"] == RESOLVER)
    stamp(report["created_at"])
    integer(report["source_id"], 1)
    for key in (
        "source_snapshot_fingerprint",
        "external_evidence_fingerprint",
        "identity_state_fingerprint",
        "dependency_fingerprint",
        "discovery_fingerprint",
    ):
        sha(report[key])
    check(
        digest(
            {k: v for k, v in report.items() if k not in {"created_at", "discovery_fingerprint"}}
        )
        == report["discovery_fingerprint"],
        "DISCOVERY_FINGERPRINT_MISMATCH",
    )
    selections = sequence(report["selections"])
    check(bool(selections))
    for selection in selections:
        exact(selection, "season ingestion_run_id")
        integer(selection["season"], 1920)
        check(selection["season"] <= 32767)
        integer(selection["ingestion_run_id"], 1)
    check(len({s["season"] for s in selections}) == len(selections))
    unique(report["candidate_filter"])
    check(bool(report["candidate_filter"]))
    check(len(report["candidate_filter"]) <= MAX_CANDIDATES, "PLANNER_INPUT_LIMIT")
    safety = report["safety"]
    exact(
        safety,
        "database_mutations_requested identity_writer_lock_requested canonical_players_created "
        "external_ids_inserted external_ids_updated external_ids_deleted "
        "operational_metadata_written external_network_retrieval approval_generated "
        "executable_plan_generated operationally_authorized",
    )
    for key, value in safety.items():
        if key in {
            "canonical_players_created",
            "external_ids_inserted",
            "external_ids_updated",
            "external_ids_deleted",
        }:
            integer(value)
            check(value == 0)
        else:
            check(value is False)
    inventory = report["evidence_inventory"]
    exact(inventory, "external records identity_records crosswalk aliases players")
    players, aliases, ownership = set(), set(), set()
    for player in sequence(inventory["players"]):
        exact(player, "player_id created_at")
        integer(player["player_id"], 1)
        stamp(player["created_at"])
        check(player["player_id"] not in players)
        players.add(player["player_id"])
    for alias in sequence(inventory["aliases"]):
        exact(alias, "player_external_id player_id namespace external_id created_at")
        integer(alias["player_external_id"], 1)
        integer(alias["player_id"], 1)
        stamp(alias["created_at"])
        string(alias["external_id"])
        check(alias["namespace"] in {"gsis", "espn"})
        if alias["namespace"] == "espn":
            ids(dict(gsis=[], espn=[alias["external_id"]]))
        check(alias["player_id"] in players)
        check(alias["player_external_id"] not in aliases)
        identity = alias["namespace"], alias["external_id"]
        check(identity not in ownership)
        aliases.add(alias["player_external_id"])
        ownership.add(identity)
    check(
        report["identity_state_fingerprint"]
        == digest({k: inventory[k] for k in ("aliases", "players")}),
        "IDENTITY_FINGERPRINT_MISMATCH",
    )
    evidence = evidence_checked(report)
    coverage_checked(report)
    cov = report["coverage"]
    check(
        report["dependency_fingerprint"]
        == digest(
            dict(
                dependencies={
                    k: cov[k]
                    for k in (
                        "verified_relational_dependencies",
                        "reviewed_non_relational_surfaces",
                        "unresolved_dependency_surfaces",
                    )
                },
                raw=cov["raw_identifier_surfaces"],
            )
        ),
        "DEPENDENCY_FINGERPRINT_MISMATCH",
    )
    seen, appearances, appearance_versions = set(), set(), {}
    appearance_grains = set()
    for candidate in sequence(report["candidates"]):
        exact(candidate, CANDIDATE_FIELDS)
        gsis = string(candidate["pending_gsis_id"])
        check(gsis not in seen)
        seen.add(gsis)
        integer(candidate["affected_rows"], 1)
        check(candidate["disposition"] in MAPPING)
        check(
            candidate["state"]
            in {
                "already_resolved",
                "route_to_synchronization",
                "verified_attachment_candidate",
                "verified_split_candidate",
                "identity_conflict",
                "insufficient_evidence",
                "dependency_conflict",
                "invalid_identifier",
            }
        )
        check(candidate["evidence_status"] in {"SUPPORTED", "UNCONFIRMED"})
        check(candidate["dependency_status"] in {"CHECKED", "UNKNOWN", "CONFLICT"})
        check(
            candidate["requires_operator_review"] is True
            and candidate["operationally_authorized"] is False
        )
        unique(candidate["blocking_reason_codes"])
        check(set(candidate["blocking_reason_codes"]) <= DIAGNOSTICS)
        check((candidate["disposition"] == "BLOCK") == bool(candidate["blocking_reason_codes"]))
        if not GSIS.fullmatch(gsis):
            check(
                candidate["disposition"] == "BLOCK"
                and "INVALID_IDENTIFIER" in candidate["blocking_reason_codes"]
            )
        unique(candidate["uncertainties"])
        ids(candidate["investigated_identifiers"])
        check(gsis in candidate["investigated_identifiers"]["gsis"])
        for name in ("canonical_ownership", "relevant_aliases"):
            unique(candidate[name], lambda v: integer(v, 1))
        check(set(candidate["canonical_ownership"]) <= players)
        check(set(candidate["relevant_aliases"]) <= aliases)
        refs = sequence(candidate["source_appearance_refs"])
        check(len(refs) == candidate["affected_rows"])
        for ref in refs:
            exact(
                ref,
                "raw_player_stats_id ingestion_run_id source_record_hash source_game_id "
                "season week observed_at",
            )
            for key in ("raw_player_stats_id", "ingestion_run_id", "season", "week"):
                integer(ref[key], 1)
            stamp(ref["observed_at"])
            sha(ref["source_record_hash"])
            string(ref["source_game_id"])
            check(
                dict(season=ref["season"], ingestion_run_id=ref["ingestion_run_id"]) in selections
            )
            grain = ref["season"], ref["ingestion_run_id"], ref["source_game_id"], gsis
            check(grain not in appearance_grains, "DUPLICATE_SOURCE_APPEARANCE")
            appearance_grains.add(grain)
            key = ref["raw_player_stats_id"], ref["ingestion_run_id"]
            check(key not in appearances)
            appearances.add(key)
            version = {k: v for k, v in ref.items() if k != "ingestion_run_id"}
            check(
                ref["raw_player_stats_id"] not in appearance_versions
                or appearance_versions[ref["raw_player_stats_id"]] == version
            )
            appearance_versions[ref["raw_player_stats_id"]] = version
        for name, target in (
            ("crosswalk_evidence", "crosswalk"),
            ("external_evidence_refs", "records"),
            ("external_identity_record_refs", "identity_records"),
        ):
            unique(candidate[name], sha)
            check(set(candidate[name]) <= inventory[target].keys())
        exact(candidate["dependency_results"], "relational_refs coverage_reference")
        check(candidate["dependency_results"]["coverage_reference"] == "coverage")
        unique(candidate["dependency_results"]["relational_refs"], sha)
        check(
            set(candidate["dependency_results"]["relational_refs"])
            <= {d["dependency_id"] for d in cov["verified_relational_dependencies"]}
        )
        _local_references(report, candidate, evidence)
    check(seen == set(report["candidate_filter"]))
    alias_bytes = {
        a["player_external_id"]: len(canonical_json(a).encode("utf-8"))
        for a in inventory["aliases"]
    }
    player_bytes = {
        p["player_id"]: len(canonical_json(p).encode("utf-8")) for p in inventory["players"]
    }
    # Bound repeated before/after/preservation expansion before constructing proposals.
    check(
        sum(
            sum(alias_bytes[i] for i in c["relevant_aliases"])
            + sum(player_bytes[i] for i in c["canonical_ownership"])
            for c in report["candidates"]
        )
        <= MAX_EXPANDED_IDENTITY_BYTES,
        "PLANNER_INPUT_LIMIT",
    )
    _counts(report)
    for item in sequence(report["diagnostics"]):
        exact(item, "raw_player_stats_id code")
        integer(item["raw_player_stats_id"], 1)
        check(
            item["code"]
            in {
                "UNMAPPED_GAME",
                "SEASON_PHASE_MISMATCH",
                "INSUFFICIENT_GAME_DATE",
                "UNMAPPED_OR_AMBIGUOUS_TEAM",
                "GAME_TEAM_MISMATCH",
            }
        )
    return report


def local_scope(report, candidate, evidence):
    inventory = report["evidence_inventory"]
    groups = []
    for claim in evidence["manifest"]["claims"]:
        group = {k: set(v) for k, v in claim["applicable_identifiers"].items()}
        for ref in claim["evidence_refs"]:
            actual = evidence["identity_records"][
                evidence["records"][digest(ref)]["record_identity"]
            ]
            for key, values in record_identifiers(actual).items():
                group[key].update(values)
        groups.append(group)
    return connected(
        dict(aliases=inventory["aliases"], records=list(inventory["crosswalk"].values())),
        candidate["pending_gsis_id"],
        [
            (g, e)
            for row in evidence["identity_records"].values()
            for g in record_identifiers(row)["gsis"]
            for e in record_identifiers(row)["espn"]
        ],
        identifier_groups=[record_identifiers(r) for r in evidence["identity_records"].values()]
        + groups,
    )


def _local_references(report, candidate, evidence):
    local = local_scope(report, candidate, evidence)
    complete = (
        report["coverage"]["crosswalk_scope_complete"] and not evidence["investigation_diagnostics"]
    )
    if complete:
        check(candidate["investigated_identifiers"] == local["identifiers"])
        check(
            set(candidate["relevant_aliases"])
            == {a["player_external_id"] for a in local["aliases"]}
        )
        check(set(candidate["canonical_ownership"]) == {a["player_id"] for a in local["aliases"]})
        check(set(candidate["crosswalk_evidence"]) == {digest(r) for r in local["records"]})
        expected, _ = relevant_identity_records(evidence, local["identifiers"])
        check(set(candidate["external_identity_record_refs"]) == set(expected))
    related = [
        c
        for c in evidence["manifest"]["claims"]
        if any(
            set(c["applicable_identifiers"][k]) & set(candidate["investigated_identifiers"][k])
            for k in ("gsis", "espn")
        )
    ]
    check(
        set(candidate["external_evidence_refs"])
        == {digest(ref) for claim in related for ref in claim["evidence_refs"]}
    )
    players = set(candidate["canonical_ownership"])
    aliases = set(candidate["relevant_aliases"])
    check(
        set(candidate["dependency_results"]["relational_refs"])
        == {
            d["dependency_id"]
            for d in report["coverage"]["verified_relational_dependencies"]
            if any(
                c["target_id"]
                in (aliases if d["referenced_table"] == "player_external_id" else players)
                for c in d["counts"]
            )
        }
    )


def _counts(report):
    counts = report["counts"]
    exact(
        counts,
        "source_rows mapped_identified_rows unmapped_identified_rows anonymous_rows "
        "signed_zero_compatibility_rows total_pending_identities "
        "selected_candidates blocked_candidates",
    )
    for value in counts.values():
        integer(value)
    check(
        counts["source_rows"]
        == counts["mapped_identified_rows"]
        + counts["unmapped_identified_rows"]
        + counts["anonymous_rows"]
    )
    check(counts["signed_zero_compatibility_rows"] <= counts["source_rows"])
    check(counts["total_pending_identities"] <= counts["unmapped_identified_rows"])
    check(counts["selected_candidates"] == len(report["candidates"]))
    check(
        counts["blocked_candidates"]
        == sum(c["disposition"] == "BLOCK" for c in report["candidates"])
    )
    scopes = sequence(report["scope_counts"])
    check(len(scopes) == len(report["selections"]))
    check(
        {(s["season"], s["ingestion_run_id"]) for s in scopes}
        == {(s["season"], s["ingestion_run_id"]) for s in report["selections"]}
    )
    for scope in scopes:
        exact(
            scope,
            "season ingestion_run_id source_rows already_mapped_rows unmapped_rows anonymous_rows",
        )
        for value in scope.values():
            integer(value)
        check(
            scope["source_rows"]
            == scope["already_mapped_rows"] + scope["unmapped_rows"] + scope["anonymous_rows"]
        )
        appearances = [
            ref
            for c in report["candidates"]
            for ref in c["source_appearance_refs"]
            if ref["season"] == scope["season"]
            and ref["ingestion_run_id"] == scope["ingestion_run_id"]
        ]
        check(len(appearances) <= scope["source_rows"] - scope["anonymous_rows"])
        for mapped, limit in ((True, "already_mapped_rows"), (False, "unmapped_rows")):
            selected = [
                c
                for c in report["candidates"]
                if any(
                    a["namespace"] == "gsis" and a["external_id"] == c["pending_gsis_id"]
                    for a in report["evidence_inventory"]["aliases"]
                )
                is mapped
            ]
            check(
                sum(
                    1
                    for c in selected
                    for ref in c["source_appearance_refs"]
                    if ref["season"] == scope["season"]
                    and ref["ingestion_run_id"] == scope["ingestion_run_id"]
                )
                <= scope[limit]
            )
    selected_pending = sum(
        bool(GSIS.fullmatch(c["pending_gsis_id"]))
        and not any(
            a["namespace"] == "gsis" and a["external_id"] == c["pending_gsis_id"]
            for a in report["evidence_inventory"]["aliases"]
        )
        for c in report["candidates"]
    )
    check(selected_pending <= counts["total_pending_identities"])
    for target, source in (
        ("source_rows", "source_rows"),
        ("mapped_identified_rows", "already_mapped_rows"),
        ("unmapped_identified_rows", "unmapped_rows"),
        ("anonymous_rows", "anonymous_rows"),
    ):
        check(counts[target] == sum(s[source] for s in scopes))


def positive_blockers(report, candidate, evidence):
    """Recheck accepted semantics; never promote an original BLOCK disposition."""
    if candidate["disposition"] == "BLOCK":
        return []
    codes = set()
    if not dependency_ready(report):
        codes.add("PLANNER_DEPENDENCY_UNVERIFIED")
    cov = report["coverage"]
    if (
        not cov["crosswalk_scope_complete"]
        or report["diagnostics"]
        or any(c["coverage_status"] != "COMPLETE" for c in evidence["coverage"])
        or evidence["investigation_diagnostics"]
        or evidence["investigation_limits"]
    ):
        codes.add("PLANNER_SCOPE_UNVERIFIED")
    local = local_scope(report, candidate, evidence)
    related = [
        c
        for c in evidence["manifest"]["claims"]
        if any(
            set(c["applicable_identifiers"][k]) & set(local["identifiers"][k])
            for k in ("gsis", "espn")
        )
    ]
    evaluated = classify(
        candidate["pending_gsis_id"],
        local,
        dict(evidence, manifest=dict(evidence["manifest"], claims=related)),
        {k: cov[k] for k in ("verified_relational_dependencies", "unresolved_dependency_surfaces")},
    )
    if any(
        candidate[k] != evaluated[k]
        for k in (
            "state",
            "disposition",
            "blocking_reason_codes",
            "evidence_status",
            "dependency_status",
        )
    ):
        codes.add("PLANNER_DISCOVERY_POSITIVE_UNSUPPORTED")
    return sorted(codes)
