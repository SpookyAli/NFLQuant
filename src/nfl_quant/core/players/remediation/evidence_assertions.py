"""Negative assertions remain evidence; only exact reviewed corrections may resolve them."""

from .evidence import direction_matches, supporting_records


def negative_assertions(pending, historical, espn, evidence, records, split_required):
    codes = set()
    resolutions = set()
    if historical is not None and espn is not None:
        for claim in evidence["manifest"]["claims"]:
            if claim["claim_type"] != "CONTRADICTION_RESOLUTION":
                continue
            for key in supporting_records(
                claim, evidence, pending=pending, historical=historical, espn=espn
            ):
                row = evidence["identity_records"][key]["identity_projection"]["fields"]
                if direction_matches(row, pending=pending, historical=historical, espn=espn):
                    resolutions.update(row.get("resolves_record_fingerprints", []))
    for record in records.values():
        projection = record["identity_projection"]
        row, states = projection["fields"], projection["assertion_states"]
        if any(state in {"NULL", "MALFORMED"} for state in states.values()):
            codes.add("EVIDENCE_SCOPE_INCOMPLETE")
        # Records have already been filtered to this candidate's connected scope.
        investigation = any(state == "VALUE" for state in projection["identifier_states"].values())
        directional = (
            historical is not None
            and row.get("pending_gsis_id") == pending
            and row.get("historical_gsis_id") == historical
            and ("espn_id" not in row or row["espn_id"] == espn)
        )
        if investigation and states["investigation_complete"] == "FALSE":
            codes.add("EVIDENCE_SCOPE_INCOMPLETE")
        negative = (
            investigation and states["no_additional_identity_conflict_found"] == "FALSE"
        ) or (
            split_required
            and directional
            and (
                states["distinct_persons"] == "FALSE"
                or states["supersedes_historical_pair"] == "FALSE"
            )
        )
        exact_resolution_scope = directional or (
            investigation
            and row.get("gsis_id") in {pending, historical}
            and row.get("espn_id", espn) == espn
        )
        if negative and not (
            exact_resolution_scope and record["record_fingerprint"] in resolutions
        ):
            codes.add("EVIDENCE_CONTRADICTION")
    return codes
