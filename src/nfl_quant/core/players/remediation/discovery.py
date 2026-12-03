"""One protected read snapshot; compact deterministic discovery, no write path."""

from datetime import UTC, datetime

from sqlalchemy import text

from nfl_quant.core.players.synchronization.plan import build_plan
from nfl_quant.core.players.synchronization.source import load_inputs, positive, selections_checked
from nfl_quant.ingestion.hashing import normalize_json_value

from .classification import classify
from .contracts import DISCOVERY, RESOLVER, DiscoveryError, digest, ordered, require
from .crosswalk import connected, investigate
from .dependencies import discover_dependencies, raw_references
from .evidence import load_evidence


def discover(engine, *, source_id, selections, candidate_ids, evidence_manifest):
    positive(source_id, "source_id")
    selections = selections_checked(selections)
    require(isinstance(candidate_ids, (list, tuple)) and bool(candidate_ids), "INVALID_IDENTIFIER")
    require(all(isinstance(g, str) and g for g in candidate_ids), "INVALID_IDENTIFIER")
    require(len(set(candidate_ids)) == len(candidate_ids), "INVALID_IDENTIFIER")
    candidates = sorted(candidate_ids)
    evidence = load_evidence(evidence_manifest)
    seeds = dict(gsis=set(candidates), espn=set())
    for claim in evidence["manifest"]["claims"]:
        for namespace, ids in claim["applicable_identifiers"].items():
            seeds[namespace].update(ids)
        # Every cited exact pair is investigated, including contradictory projections.
        for ref in claim["evidence_refs"]:
            for namespace in seeds:
                value = ref["selected_fields"].get(namespace + "_id")
                if isinstance(value, str):
                    seeds[namespace].add(value)
            for field in ("historical_gsis_id", "pending_gsis_id", "corrected_gsis_id"):
                value = ref["selected_fields"].get(field)
                if isinstance(value, str):
                    seeds["gsis"].add(value)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '15s'"))
            connection.execute(text("SET LOCAL lock_timeout = '2s'"))
            require(
                connection.execute(text("SHOW transaction_read_only")).scalar_one() == "on",
                "SOURCE_INTEGRITY_FAILURE",
            )
            require(
                connection.execute(text("SHOW transaction_isolation")).scalar_one()
                == "repeatable read",
                "SOURCE_INTEGRITY_FAILURE",
            )
            try:
                inputs = load_inputs(connection, source_id, selections)
                sync = build_plan(inputs, candidates)
            except ValueError as exc:
                raise DiscoveryError("SOURCE_INTEGRITY_FAILURE") from exc
            scope = investigate(connection, source_id, seeds)
            dependencies = discover_dependencies(
                connection, scope, evidence["manifest"]["dependency_review"]
            )
            raw = raw_references(connection, source_id, scope["identifiers"])
    for result in raw:
        if result["coverage_status"] == "UNKNOWN":
            dependencies["unresolved_dependency_surfaces"].append(result["surface"])
    dependencies["unresolved_dependency_surfaces"] = sorted(
        set(dependencies["unresolved_dependency_surfaces"])
    )
    global_codes = list(scope["diagnostics"])
    if sync["diagnostics"]:
        global_codes.append("SOURCE_INTEGRITY_FAILURE")
    inventory = {digest(r): r for r in scope["records"]}
    findings = []
    extra_pairs = [
        (g, e)
        for c in evidence["manifest"]["claims"]
        for g in c["applicable_identifiers"]["gsis"]
        for e in c["applicable_identifiers"]["espn"]
    ]
    for candidate in sync["candidates"]:
        gsis = candidate["gsis_id"]
        local = connected(scope, gsis, extra_pairs)
        related_claims = [
            c
            for c in evidence["manifest"]["claims"]
            if set(c["applicable_identifiers"]["gsis"]) & set(local["identifiers"]["gsis"])
            or set(c["applicable_identifiers"]["espn"]) & set(local["identifiers"]["espn"])
        ]
        candidate_evidence = dict(
            evidence, manifest=dict(evidence["manifest"], claims=related_claims)
        )
        result = classify(gsis, local, candidate_evidence, dependencies, global_codes)
        local_players = {r["player_id"] for r in local["aliases"]}
        local_aliases = {r["player_external_id"] for r in local["aliases"]}
        findings.append(
            dict(
                pending_gsis_id=gsis,
                affected_rows=candidate["affected_rows"],
                source_appearance_refs=[
                    {
                        k: r[k]
                        for k in (
                            "raw_player_stats_id",
                            "ingestion_run_id",
                            "source_record_hash",
                            "source_game_id",
                            "season",
                            "week",
                            "observed_at",
                        )
                    }
                    for r in candidate["rows"]
                ],
                investigated_identifiers=local["identifiers"],
                canonical_ownership=sorted({r["player_id"] for r in local["aliases"]}),
                relevant_aliases=[r["player_external_id"] for r in local["aliases"]],
                crosswalk_evidence=sorted(digest(r) for r in local["records"]),
                external_evidence_refs=sorted(
                    {digest(r) for c in related_claims for r in c["evidence_refs"]}
                ),
                dependency_results=dict(
                    relational_refs=sorted(
                        r["dependency_id"]
                        for r in dependencies["verified_relational_dependencies"]
                        if any(
                            c["target_id"]
                            in (
                                local_aliases
                                if r["referenced_table"] == "player_external_id"
                                else local_players
                            )
                            for c in r["counts"]
                        )
                    ),
                    coverage_reference="coverage",
                ),
                **result,
            )
        )
    counts = sync["counts"]
    report = normalize_json_value(
        dict(
            contract_version=DISCOVERY,
            resolver_version=RESOLVER,
            created_at=datetime.now(UTC).isoformat(),
            source_id=source_id,
            selections=selections,
            candidate_filter=candidates,
            source_snapshot_fingerprint=sync["snapshot_fingerprint"],
            external_evidence_fingerprint=evidence["external_evidence_fingerprint"],
            identity_state_fingerprint=digest(
                dict(aliases=scope["aliases"], players=scope["players"])
            ),
            dependency_fingerprint=digest(dict(dependencies=dependencies, raw=raw)),
            scope_counts=sync["scope_counts"],
            counts=dict(
                source_rows=counts["source_rows"],
                mapped_identified_rows=counts["already_mapped_rows"],
                unmapped_identified_rows=counts["unmapped_rows"],
                anonymous_rows=counts["anonymous_rows"],
                signed_zero_compatibility_rows=counts["signed_zero_compatibility_rows"],
                total_pending_identities=counts["distinct_unmapped_gsis"],
                selected_candidates=len(findings),
                blocked_candidates=sum(c["disposition"] == "BLOCK" for c in findings),
            ),
            candidates=ordered(findings),
            diagnostics=ordered(sync["diagnostics"]),
            coverage=dict(
                **dependencies,
                raw_identifier_surfaces=raw,
                crosswalk_scope_complete=scope["complete"],
            ),
            evidence_inventory=dict(
                external=dict(
                    evidence["manifest"],
                    claims=[
                        dict(c, evidence_refs=[digest(r) for r in c["evidence_refs"]])
                        for c in evidence["manifest"]["claims"]
                    ],
                ),
                records=evidence["records"],
                crosswalk=inventory,
                aliases=scope["aliases"],
                players=scope["players"],
            ),
            safety=dict(
                database_mutations_requested=False,
                identity_writer_lock_requested=False,
                canonical_players_created=0,
                external_ids_inserted=0,
                external_ids_updated=0,
                external_ids_deleted=0,
                operational_metadata_written=False,
                external_network_retrieval=False,
                approval_generated=False,
                executable_plan_generated=False,
                operationally_authorized=False,
            ),
        )
    )
    report["discovery_fingerprint"] = digest({k: v for k, v in report.items() if k != "created_at"})
    return report
