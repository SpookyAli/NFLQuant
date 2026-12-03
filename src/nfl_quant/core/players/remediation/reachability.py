"""Reviewed zero-parent reachability proofs, not arbitrary relational execution."""

VERSION_RELATION = ("core", "player_game_stats_version")
MEMBER_RELATION = ("core", "player_game_stats_publication_member")
IDENTITY_COLUMNS = ["player_game_stats_version_id", "game_id", "player_id", "team_id"]
MAX_DEPENDENCY_EDGES = 512


def reviewed_statistics_edge(result):
    return (
        (result["referenced_schema"], result["referenced_table"]) == VERSION_RELATION
        and (result["referencing_schema"], result["referencing_table"]) == MEMBER_RELATION
        and result["constraint_name"] == "fk_pgs_member_version_identity"
        and result["referencing_columns"] == IDENTITY_COLUMNS
        and result["referenced_columns"] == IDENTITY_COLUMNS
    )


def prove_empty_statistics_path(results, root_scope, visibility_verified):
    """All applicable incoming paths must prove scoped emptiness, never table emptiness."""
    if not visibility_verified or len(results) > MAX_DEPENDENCY_EDGES:
        return set()
    incoming = [
        r for r in results if (r["referencing_schema"], r["referencing_table"]) == VERSION_RELATION
    ]
    # Cycles, self edges, unknown semantics, unvalidated FKs and failed counts all
    # break this proof. Incoming means every identity-root-reachable path to versions.
    if not incoming or any(
        r["coverage_status"] != "INSPECTED"
        or r["category"] == "unknown_dependency_rows"
        or not r["constraint_validated"]
        or any(c["matching_rows"] != 0 for c in r["counts"])
        for r in incoming
    ):
        return set()
    proven = set()
    for result in results:
        child = result["referencing_schema"], result["referencing_table"]
        if not (reviewed_statistics_edge(result) and result["constraint_validated"]):
            continue
        alternate = [
            r
            for r in results
            if r is not result and (r["referencing_schema"], r["referencing_table"]) == child
        ]
        if any(
            r["coverage_status"] != "INSPECTED"
            or not r["constraint_validated"]
            or r["category"] == "unknown_dependency_rows"
            or any(c["matching_rows"] != 0 for c in r["counts"])
            for r in alternate
        ):
            continue
        result.update(
            coverage_status="PROVEN_UNREACHABLE",
            diagnostic=None,
            referencing_relation=".".join(child),
            referenced_relation=".".join(VERSION_RELATION),
            dependency_path=[r["dependency_path"] + [".".join(child)] for r in incoming]
            + [r["dependency_path"] for r in alternate],
            root_identity_scope=root_scope,
            supporting_dependency_refs=sorted(r["dependency_id"] for r in incoming + alternate),
            proof_basis="All applicable incoming identity-scoped version sets are empty in the "
            "same verified read-only snapshot; the reviewed composite FK is validated.",
            limitations=[
                "Scoped reachability only; not global table emptiness. Nonempty, changed, "
                "unknown or cyclic paths require separate review; no dependency repair."
            ],
        )
        proven.add(".".join((*child, result["constraint_name"])))
    return proven
