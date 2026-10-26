"""Deterministic identity proposals and explicit approval validation; no database writes."""

import re
from datetime import UTC, datetime

from nfl_quant.core.players.synchronization.source import positive, selections_checked
from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
    canonical_json,
    normalize_json_value,
)

CONTRACT = "player_identity_sync_v1"
RESOLVER = "player_identity_sync_resolver_v1"
APPROVAL = "player_identity_sync_approval_v1"
GSIS = re.compile(r"00-[0-9]{7}\Z")


def ordered(rows):
    return sorted(normalize_json_value(rows), key=canonical_json)


def fingerprint(plan):
    return build_source_record_hash(
        {k: v for k, v in plan.items() if k not in ("created_at", "plan_fingerprint")}
    )


def build_plan(inputs, candidate_ids=None):
    source_id = positive(inputs["source_id"], "source_id")
    selections = selections_checked(inputs["selections"])
    groups, anonymous, refs, diagnostics = {}, [], [], []
    games = {g["external_id"]: g for g in inputs["games"]}
    relevant_teams = []
    for row in inputs["rows"]:
        ref = {
            k: row[k]
            for k in (
                "raw_player_stats_id",
                "source_record_hash",
                "source_game_id",
                "source_team",
                "source_player_id",
                "season",
                "week",
                "season_type",
                "observed_at",
            )
        }
        ref["ingestion_run_id"] = row["observation_run_id"]
        # Names/positions are descriptive only; no classification below consults them.
        ref["descriptors"] = {
            k: row["raw_payload"][k]
            for k in ("player_name", "player_display_name", "position")
            if k in row["raw_payload"]
        }
        refs.append(ref)
        gid = row["source_player_id"]
        if gid is None:
            anonymous.append(dict(ref, state="anonymous", action="NO_OP"))
        else:
            groups.setdefault(gid, []).append(ref)
        game = games.get(row["source_game_id"])
        issue = None
        if game is None:
            issue = "UNMAPPED_GAME"
        elif (
            game["season"] != row["season"]
            or game["week"] != row["week"]
            or {"REG": "regular", "POST": "postseason"}.get(row["season_type"])
            != game["season_phase"]
        ):
            issue = "SEASON_PHASE_MISMATCH"
        else:
            matches = [t for t in inputs["teams"] if t["external_id"] == row["source_team"]]
            relevant_teams.extend(matches)
            if game["kickoff_at"] is None:
                issue = "INSUFFICIENT_GAME_DATE"
            else:
                date = game["kickoff_at"].astimezone(UTC).date()
                matches = [
                    t
                    for t in matches
                    if (t["valid_from"] is None or t["valid_from"] <= date)
                    and (t["valid_to"] is None or t["valid_to"] >= date)
                ]
                if len(matches) != 1:
                    issue = "UNMAPPED_OR_AMBIGUOUS_TEAM"
                elif matches[0]["team_id"] not in (game["home_team_id"], game["away_team_id"]):
                    issue = "GAME_TEAM_MISMATCH"
        if issue:
            diagnostics.append(dict(raw_player_stats_id=row["raw_player_stats_id"], code=issue))
    crosswalk = ordered(inputs["crosswalk"])
    mappings = inputs["mappings"]
    players = set(inputs["players"])
    evidence_by_gsis, evidence_by_espn, owners_by_id, aliases_by_player = {}, {}, {}, {}
    for evidence in crosswalk:
        evidence_by_gsis.setdefault(evidence["gsis_id"], []).append(evidence)
        if evidence["espn_id"] is not None:
            evidence_by_espn.setdefault(evidence["espn_id"], []).append(evidence)
    for mapping in mappings:
        owners_by_id.setdefault((mapping["namespace"], mapping["external_id"]), set()).add(
            mapping["player_id"]
        )
        aliases_by_player.setdefault(mapping["player_id"], []).append(mapping)
    candidates = []
    relevant_ids, relevant_players = set(), set()
    mapped_rows = unmapped_rows = 0
    for gid, appearances in sorted(groups.items()):
        evidence = evidence_by_gsis.get(gid, [])
        espn = sorted({r["espn_id"] for r in evidence if r["espn_id"] is not None})
        reverse = ordered([r for e in espn for r in evidence_by_espn[e]])
        crosswalk_conflicts = []
        if len(espn) > 1:
            crosswalk_conflicts.append(
                dict(code="GSIS_HAS_MULTIPLE_ESPN", gsis_id=gid, espn_ids=espn)
            )
        for e in espn:
            related_gsis = sorted(
                {r["gsis_id"] for r in evidence_by_espn[e] if r["gsis_id"] is not None}
            )
            if len(related_gsis) > 1:
                crosswalk_conflicts.append(
                    dict(code="ESPN_HAS_MULTIPLE_GSIS", espn_id=e, gsis_ids=related_gsis)
                )
        keys = {("gsis", gid)} | {("espn", e) for e in espn}
        owners = set().union(*(owners_by_id.get(key, set()) for key in keys))
        direct = owners_by_id.get(("gsis", gid), set())
        if not direct and len(owners) == 1:
            target = next(iter(owners))
            other_gsis = sorted(
                {
                    r["external_id"]
                    for r in aliases_by_player.get(target, [])
                    if r["namespace"] == "gsis" and r["external_id"] != gid
                }
            )
            if other_gsis:
                crosswalk_conflicts.append(
                    dict(
                        code="CANONICAL_TARGET_HAS_OTHER_GSIS",
                        player_id=target,
                        gsis_ids=other_gsis,
                    )
                )
        relevant_ids.update(keys)
        reverse_ids = {("gsis", r["gsis_id"]) for r in reverse if r["gsis_id"] is not None}
        relevant_ids.update(reverse_ids)
        relevant_players.update(set().union(*(owners_by_id.get(key, set()) for key in reverse_ids)))
        relevant_players.update(owners)
        if direct:
            mapped_rows += len(appearances)
        else:
            unmapped_rows += len(appearances)
        player_id, uncertainty = None, []
        if not GSIS.fullmatch(gid):
            state, action = "invalid_gsis", "BLOCK"
        elif crosswalk_conflicts or len(owners) > 1 or not owners <= players:
            state, action = "identity_conflict", "BLOCK"
        elif any(not re.fullmatch(r"[0-9]+", e) or int(e) <= 0 for e in espn):
            state, action = "insufficient_evidence", "BLOCK"
        elif direct:
            state, action, player_id = "already_mapped", "NO_OP", next(iter(direct))
        elif owners:
            state, action, player_id = (
                "link_existing_verified",
                "ATTACH_EXISTING",
                next(iter(owners)),
            )
        else:
            state, action = "new_gsis_candidate", "CREATE_GSIS_ONLY"
            uncertainty.append("An unidentified ESPN-only canonical duplicate may exist")
        candidates.append(
            dict(
                namespace="gsis",
                gsis_id=gid,
                state=state,
                proposed_action=action,
                player_id=player_id,
                affected_rows=len(appearances),
                games=sorted({r["source_game_id"] for r in appearances}),
                rows=ordered(appearances),
                crosswalk=evidence,
                reverse_crosswalk=reverse,
                crosswalk_conflicts=crosswalk_conflicts,
                espn_ids=espn,
                uncertainties=uncertainty,
                decision="pending",
            )
        )
    # Relevant aliases catch contradictory/stale ownership, including changes on a proposed target.
    identity_state = ordered(
        [
            r
            for r in mappings
            if r["player_id"] in relevant_players
            or (r["namespace"], r["external_id"]) in relevant_ids
        ]
    )
    if candidate_ids is not None:
        if (
            not isinstance(candidate_ids, (list, tuple))
            or not candidate_ids
            or len(set(candidate_ids)) != len(candidate_ids)
        ):
            raise ValueError("Candidate filter must explicitly enumerate distinct GSIS IDs")
        if not set(candidate_ids) <= set(groups):
            raise ValueError("Unknown GSIS in candidate filter")
        candidates = [c for c in candidates if c["gsis_id"] in candidate_ids]
        candidate_ids = sorted(candidate_ids)
    snapshot = dict(
        runs=ordered(inputs["runs"]),
        rows=ordered(refs),
        crosswalk=crosswalk,
        games=ordered(inputs["games"]),
        teams=ordered(list({canonical_json(t): t for t in relevant_teams}.values())),
    )
    scope_counts = []
    mapped_ids = {r["external_id"] for r in mappings if r["namespace"] == "gsis"}
    for selection in selections:
        selected_rows = [
            r
            for r in refs
            if r["season"] == selection["season"]
            and r["ingestion_run_id"] == selection["ingestion_run_id"]
        ]
        scope_counts.append(
            dict(
                selection,
                source_rows=len(selected_rows),
                anonymous_rows=sum(r["source_player_id"] is None for r in selected_rows),
                already_mapped_rows=sum(r["source_player_id"] in mapped_ids for r in selected_rows),
                unmapped_rows=sum(
                    r["source_player_id"] is not None and r["source_player_id"] not in mapped_ids
                    for r in selected_rows
                ),
            )
        )
    result = normalize_json_value(
        dict(
            contract_version=CONTRACT,
            resolver_version=RESOLVER,
            source_id=source_id,
            selections=selections,
            candidate_filter=candidate_ids,
            created_at=datetime.now(UTC).isoformat(),
            snapshot=snapshot,
            snapshot_fingerprint=build_source_record_hash(snapshot),
            identity_state=identity_state,
            candidates=candidates,
            scope_counts=scope_counts,
            anonymous=ordered(anonymous),
            diagnostics=ordered(diagnostics),
            counts=dict(
                signed_zero_compatibility_rows=inputs.get("signed_zero_compatibility_rows", 0),
                source_rows=len(refs),
                identified_rows=len(refs) - len(anonymous),
                anonymous_rows=len(anonymous),
                already_mapped_rows=mapped_rows,
                unmapped_rows=unmapped_rows,
                distinct_unmapped_gsis=sum(
                    ("gsis", gid) not in owners_by_id for gid in groups if GSIS.fullmatch(gid)
                ),
                candidate_states={
                    state: sum(c["state"] == state for c in candidates)
                    for state in (
                        "already_mapped",
                        "link_existing_verified",
                        "new_gsis_candidate",
                        "identity_conflict",
                        "insufficient_evidence",
                        "invalid_gsis",
                    )
                },
            ),
        )
    )
    result["plan_fingerprint"] = fingerprint(result)
    return result


def validate_plan(plan):
    if (
        not isinstance(plan, dict)
        or plan.get("contract_version") != CONTRACT
        or plan.get("resolver_version") != RESOLVER
    ):
        raise ValueError("Unsupported identity plan")
    if plan.get("plan_fingerprint") != fingerprint(plan):
        raise ValueError("Tampered plan fingerprint")
    selections_checked(plan["selections"])
    positive(plan["source_id"], "source_id")


def validate_approval(plan, approval):
    validate_plan(plan)
    required = {
        "contract_version",
        "plan_fingerprint",
        "source_id",
        "selections",
        "review_id",
        "decisions",
    }
    if not isinstance(approval, dict) or set(approval) != required:
        raise ValueError("Malformed approval manifest")
    positive(approval["source_id"], "approved source_id")
    selections_checked(approval["selections"])
    if (
        approval["contract_version"] != APPROVAL
        or approval["plan_fingerprint"] != plan["plan_fingerprint"]
        or approval["source_id"] != plan["source_id"]
        or approval["selections"] != plan["selections"]
    ):
        raise ValueError("Approval does not match exact pinned plan")
    if not isinstance(approval["review_id"], str) or not approval["review_id"].strip():
        raise ValueError("Operator review reference is required")
    if plan["diagnostics"] or any(c["proposed_action"] == "BLOCK" for c in plan["candidates"]):
        raise ValueError("Unresolved integrity/identity conflicts block this plan")
    decisions = approval["decisions"]
    if not isinstance(decisions, list) or not decisions:
        raise ValueError("Individual decisions are required")
    expected = {c["gsis_id"]: c for c in plan["candidates"]}
    seen = set()
    for decision in decisions:
        if not isinstance(decision, dict) or set(decision) != {
            "gsis_id",
            "decision",
            "action",
            "player_id",
            "evidence_basis",
            "acknowledge_espn_duplicate_risk",
        }:
            raise ValueError("Malformed individual approval")
        gid = decision["gsis_id"]
        if (
            not isinstance(gid, str)
            or gid not in expected
            or gid in seen
            or not GSIS.fullmatch(gid)
        ):
            raise ValueError("Unknown, duplicate or invalid approved GSIS")
        seen.add(gid)
        candidate = expected[gid]
        if (
            decision["decision"] != "approve"
            or decision["action"] != candidate["proposed_action"]
            or decision["player_id"] != candidate["player_id"]
        ):
            raise ValueError("Approval action/target does not match proposal")
        if candidate["player_id"] is not None:
            positive(decision["player_id"], "approved player_id")
        if (
            not isinstance(decision["evidence_basis"], str)
            or not decision["evidence_basis"].strip()
        ):
            raise ValueError("Reviewed evidence basis is required")
        if not isinstance(decision["acknowledge_espn_duplicate_risk"], bool):
            raise ValueError("Risk acknowledgement must be Boolean")
        if (
            decision["action"] == "CREATE_GSIS_ONLY"
            and decision["acknowledge_espn_duplicate_risk"] is not True
        ):
            raise ValueError("GSIS-only creation requires duplicate-risk acknowledgement")
    if seen != set(expected):
        raise ValueError("Every selected candidate requires an individually enumerated decision")
    normalized = dict(approval, decisions=sorted(decisions, key=lambda d: d["gsis_id"]))
    return build_source_record_hash(normalized)
