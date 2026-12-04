"""Conservative discovery dispositions, never executable identity instructions."""

from nfl_quant.core.players.synchronization.plan import GSIS

from .evidence import (
    direction_matches,
    relevant_identity_records,
    supported_claim,
    supporting_records,
)
from .evidence_assertions import negative_assertions


def classify(gsis, local, evidence, dependencies, global_codes=()):
    related = evidence["manifest"]["claims"]
    claims = [c for c in related if gsis in c["applicable_identifiers"]["gsis"]]
    valid = [c for c in claims if supported_claim(c, evidence)]
    codes = set(global_codes)
    if any(r["coverage_status"] != "COMPLETE" for r in evidence["coverage"]):
        codes.add("EVIDENCE_SCOPE_INCOMPLETE")
    identity_records, _ = relevant_identity_records(evidence, local["identifiers"])
    codes.update(evidence["investigation_diagnostics"])
    uncertainties = [
        "Discovery is not operational authorization.",
        "Declared external review is not independent proof of provider authenticity.",
    ]
    if dependencies["unresolved_dependency_surfaces"]:
        codes.add("DEPENDENCY_SCOPE_UNKNOWN")
    players = {r["player_id"] for r in local["aliases"]}
    alias_ids = {r["player_external_id"] for r in local["aliases"]}
    for result in dependencies["verified_relational_dependencies"]:
        relevant = alias_ids if result["referenced_table"] == "player_external_id" else players
        if any(r["target_id"] in relevant and r["matching_rows"] > 0 for r in result["counts"]):
            if result["category"] == "functional_dependency_rows":
                codes.add("FUNCTIONAL_DEPENDENCY_EXISTS")
            elif result["category"] == "alias_dependency_rows":
                codes.add("ALIAS_DEPENDENCY_EXISTS")
    if not GSIS.fullmatch(gsis):
        codes.add("INVALID_IDENTIFIER")
    if not claims:
        codes.add("EVIDENCE_MISSING")
    if any(c not in valid for c in claims):
        codes.add("EVIDENCE_CLAIM_UNSUPPORTED")
    aliases = local["aliases"]
    direct = {
        a["player_id"] for a in aliases if a["namespace"] == "gsis" and a["external_id"] == gsis
    }
    pair_claims = [c for c in valid if c["claim_type"] in {"GSIS_ESPN_PAIR", "ESPN_OWNERSHIP"}]
    pairs = {(gsis, c["applicable_identifiers"]["espn"][0]) for c in pair_claims}
    # All cited structured pair evidence participates in contradiction detection, even
    # when another supported claim would otherwise justify the desired disposition.
    for record in identity_records.values():
        projection = record["identity_projection"]
        row = projection["fields"]
        if all(projection["identifier_states"][name] == "VALUE" for name in ("gsis_id", "espn_id")):
            pairs.add((row["gsis_id"], row["espn_id"]))
    pairs.update(
        (r["gsis_id"], r["espn_id"])
        for r in local["records"]
        if r["gsis_id"] is not None and r["espn_id"] is not None
    )
    espn = {e for g, e in pairs if g == gsis}
    espn.update(e for c in claims for e in c["applicable_identifiers"]["espn"])
    if len(espn) > 1:
        codes.add("EVIDENCE_CONTRADICTION")
    other_gsis = {
        a["external_id"] for a in aliases if a["namespace"] == "gsis" and a["external_id"] != gsis
    }
    owners = {
        a["player_id"] for a in aliases if a["namespace"] == "espn" and a["external_id"] in espn
    }
    codes.update(
        negative_assertions(
            gsis,
            next(iter(other_gsis)) if len(other_gsis) == 1 else None,
            next(iter(espn)) if len(espn) == 1 else None,
            evidence,
            identity_records,
            split_required=bool(owners and other_gsis),
        )
    )
    if len(owners) > 1 or len(direct) > 1:
        codes.add("EXISTING_OWNER_MISMATCH")
    if len({a["external_id"] for a in aliases if a["namespace"] == "espn"}) > 1:
        codes.add("CANONICAL_ALIAS_CONFLICT")
    # Incompatible corrections remain contradictions even if they would otherwise
    # divert the candidate into an attachment/onboarding branch instead of a split.
    for record in identity_records.values():
        projection = record["identity_projection"]
        if projection["record_type"] != "CORRECTION":
            continue
        row = projection["fields"]
        if (
            row.get("pending_gsis_id") != gsis
            or row.get("historical_gsis_id") == gsis
            or ("corrected_gsis_id" in row and row["corrected_gsis_id"] != gsis)
            or ("espn_id" in row and row["espn_id"] not in espn)
            or (
                row.get("supersedes_historical_pair") is True
                and row.get("corrected_gsis_id") != gsis
            )
        ):
            codes.add("EVIDENCE_CONTRADICTION")
    kinds = {c["claim_type"] for c in valid}
    state, disposition = "insufficient_evidence", "BLOCK"
    if direct:
        if owners and direct != owners:
            codes.add("PENDING_GSIS_ALREADY_ASSIGNED")
        if other_gsis:
            codes.add("CANONICAL_ALIAS_CONFLICT")
        if pair_claims and owners == direct and not other_gsis:
            state, disposition = "already_resolved", "NO_OP"
        else:
            codes.add("IDENTITY_LINK_UNCONFIRMED")
    elif owners and other_gsis:
        required = {"DISTINCT_PERSONS", "ESPN_OWNERSHIP", "CONTRADICTION_RESOLUTION"}
        historical = next(iter(other_gsis)) if len(other_gsis) == 1 else None
        investigated_espn = next(iter(espn)) if len(espn) == 1 else None
        scoped = [
            c
            for c in valid
            if supporting_records(
                c, evidence, pending=gsis, historical=historical, espn=investigated_espn
            )
            and set(c["applicable_identifiers"]["gsis"]) == {gsis, historical}
            and (
                c["claim_type"] == "DISTINCT_PERSONS"
                or set(c["applicable_identifiers"]["espn"]) == espn
            )
        ]
        scoped_kinds = {c["claim_type"] for c in scoped} | (kinds & {"ESPN_OWNERSHIP"})
        if "DISTINCT_PERSONS" not in scoped_kinds:
            codes.add("HISTORICAL_IDENTITY_UNVERIFIED")
        if "ESPN_OWNERSHIP" not in kinds:
            codes.add("ESPN_OWNERSHIP_UNCONFIRMED")
        refs_distinct = set().union(
            *(
                supporting_records(
                    c, evidence, pending=gsis, historical=historical, espn=investigated_espn
                )
                for c in scoped
                if c["claim_type"] == "DISTINCT_PERSONS"
            )
        )
        refs_ownership = set().union(
            *(supporting_records(c, evidence) for c in valid if c["claim_type"] == "ESPN_OWNERSHIP")
        )
        for record in identity_records.values():
            if record["identity_projection"][
                "record_type"
            ] == "CORRECTION" and not direction_matches(
                record["identity_projection"]["fields"],
                pending=gsis,
                historical=historical,
                espn=investigated_espn,
            ):
                codes.add("EVIDENCE_CONTRADICTION")
        if (
            historical is not None
            and required <= scoped_kinds
            and any(
                d != o
                and evidence["identity_records"][d]["record_fingerprint"]
                != evidence["identity_records"][o]["record_fingerprint"]
                for d in refs_distinct
                for o in refs_ownership
            )
            and all(g in {historical, gsis} and e in espn for g, e in pairs)
            and len(players) == len(owners) == 1
        ):
            state, disposition = "verified_split_candidate", "POTENTIAL_SPLIT_MISLINKED_IDENTITY"
        else:
            codes.add("CANONICAL_ALIAS_CONFLICT")
    elif owners:
        if pair_claims and len(owners) == 1:
            state, disposition = "verified_attachment_candidate", "POTENTIAL_ATTACH_VERIFIED_GSIS"
        else:
            codes.add("IDENTITY_LINK_UNCONFIRMED")
    elif "NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND" in kinds and not other_gsis:
        state, disposition = "route_to_synchronization", "ROUTE_TO_SYNCHRONIZATION"
        uncertainties.append(
            "An unidentified ESPN-only duplicate may still exist; separate "
            "synchronization approval and risk acknowledgement are required."
        )
    else:
        codes.add("IDENTITY_LINK_UNCONFIRMED")
    if disposition != "POTENTIAL_SPLIT_MISLINKED_IDENTITY":
        for e in espn:
            if len({g for g, identifier in pairs if identifier == e}) > 1:
                codes.add("EVIDENCE_CONTRADICTION")
    if codes:
        disposition = "BLOCK"
        if "INVALID_IDENTIFIER" in codes:
            state = "invalid_identifier"
        elif codes & {
            "DEPENDENCY_SCOPE_UNKNOWN",
            "FUNCTIONAL_DEPENDENCY_EXISTS",
            "ALIAS_DEPENDENCY_EXISTS",
        }:
            state = "dependency_conflict"
        elif codes & {
            "EVIDENCE_CONTRADICTION",
            "CANONICAL_ALIAS_CONFLICT",
            "EXISTING_OWNER_MISMATCH",
            "PENDING_GSIS_ALREADY_ASSIGNED",
        }:
            state = "identity_conflict"
        else:
            state = "insufficient_evidence"
    return dict(
        state=state,
        disposition=disposition,
        blocking_reason_codes=sorted(codes),
        evidence_status="SUPPORTED" if claims and len(valid) == len(claims) else "UNCONFIRMED",
        dependency_status="UNKNOWN"
        if dependencies["unresolved_dependency_surfaces"]
        else "CONFLICT"
        if codes & {"FUNCTIONAL_DEPENDENCY_EXISTS", "ALIAS_DEPENDENCY_EXISTS"}
        else "CHECKED",
        uncertainties=uncertainties,
        requires_operator_review=True,
        operationally_authorized=False,
    )
