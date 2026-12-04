"""Dynamic PostgreSQL FK inventories, exact counts and explicit coverage uncertainty."""

from sqlalchemy import String, bindparam, text

from .contracts import SURFACES, digest, ordered
from .pbp_references import inspect_pbp
from .reachability import (
    MAX_DEPENDENCY_EDGES,
    prove_empty_statistics_path,
    reviewed_statistics_edge,
)

CATALOG = text("""
SELECT ns.nspname AS referencing_schema, rel.relname AS referencing_table,
       ARRAY(SELECT a.attname FROM unnest(c.conkey) WITH ORDINALITY k(num, ord)
             JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.num ORDER BY k.ord)
         AS referencing_columns,
       nt.nspname AS referenced_schema, target.relname AS referenced_table,
       ARRAY(SELECT a.attname FROM unnest(c.confkey) WITH ORDINALITY k(num, ord)
             JOIN pg_attribute a ON a.attrelid=c.confrelid AND a.attnum=k.num ORDER BY k.ord)
         AS referenced_columns,
       c.conname AS constraint_name, pg_get_constraintdef(c.oid) AS constraint_definition,
       c.convalidated AS constraint_validated
FROM pg_constraint c JOIN pg_class rel ON rel.oid=c.conrelid
JOIN pg_namespace ns ON ns.oid=rel.relnamespace
JOIN pg_class target ON target.oid=c.confrelid
JOIN pg_namespace nt ON nt.oid=target.relnamespace
WHERE c.contype='f' ORDER BY ns.nspname, rel.relname, c.conname
""")
FUNCTIONAL = {
    ("core", "player_game_stats_version"),
    ("features", "player_game_availability"),
    ("features", "team_game_qb_context"),
    ("features", "team_game_pregame_context"),
}
RAW_SURFACES = (
    ("nflverse_player_stats_weekly", "source_player_id", "gsis", "player_stats_weekly", "season"),
    ("nflverse_depth_chart_weekly", "gsis_id", "gsis", "depth_charts", "source_partition_season"),
    ("nflverse_depth_chart_weekly", "espn_id", "espn", "depth_charts", "source_partition_season"),
    ("nflverse_depth_chart_snapshot", "gsis_id", "gsis", "depth_charts", "source_partition_season"),
    ("nflverse_depth_chart_snapshot", "espn_id", "espn", "depth_charts", "source_partition_season"),
    ("nflverse_injury_report", "gsis_id", "gsis", "injuries", "season"),
)


def guarded(connection, operation):
    try:
        with connection.begin_nested():
            return operation()
    except Exception:
        return None


def discover_dependencies(connection, scope, review):
    catalog = guarded(
        connection,
        lambda: [
            dict(r)
            for r in connection.execute(CATALOG).mappings().fetchmany(MAX_DEPENDENCY_EDGES + 1)
        ],
    )
    results, unresolved = [], []
    if catalog is None:
        unresolved.append("catalog:query_failed")
        catalog = []
    if len(catalog) > MAX_DEPENDENCY_EDGES:
        unresolved.append("catalog:resource_limit")
    present = {
        (r["referencing_schema"], r["referencing_table"])
        for r in catalog
        if r["referenced_schema"] == "core" and r["referenced_table"] == "player"
    }
    for schema, table in sorted(FUNCTIONAL | {("core", "player_external_id")}):
        if (schema, table) not in present:
            unresolved.append(f"baseline_fk_missing:{schema}.{table}")
    if not any(reviewed_statistics_edge(fk) for fk in catalog):
        unresolved.append(
            "baseline_fk_missing:core.player_game_stats_publication_member.version_identity"
        )
    quote = connection.dialect.identifier_preparer.quote_identifier
    roots = {
        ("core", "player"): (
            "player_id",
            sorted(
                {r["player_id"] for r in scope["players"]}
                | {r["player_id"] for r in scope["aliases"]}
            ),
        ),
        ("core", "player_external_id"): (
            "player_external_id",
            [r["player_external_id"] for r in scope["aliases"]],
        ),
    }
    reachable = set(roots)
    changed = True
    while changed:
        before = set(reachable)
        for fk in catalog:
            if (fk["referenced_schema"], fk["referenced_table"]) in reachable:
                reachable.add((fk["referencing_schema"], fk["referencing_table"]))
        changed = before != reachable
    for fk in catalog:
        target = fk["referenced_schema"], fk["referenced_table"]
        if target not in reachable:
            continue
        result = dict(
            fk,
            dependency_id=digest(fk),
            counts=[],
            coverage_status="UNKNOWN",
            category="unknown_dependency_rows",
            dependency_path=[
                ".".join(target),
                fk["referencing_schema"] + "." + fk["referencing_table"],
            ],
        )
        child = fk["referencing_schema"], fk["referencing_table"]
        constraint_key = ".".join((*child, fk["constraint_name"]))
        if (
            target not in roots
            or len(fk["referencing_columns"]) != 1
            or fk["referenced_columns"] != [roots[target][0]]
            or not fk["constraint_validated"]
        ):
            result["diagnostic"] = "UNSUPPORTED_DEPENDENCY_STRUCTURE"
            result["coverage_status"] = "UNSUPPORTED"
            unresolved.append(constraint_key)
            results.append(result)
            continue
        if target == ("core", "player_external_id"):
            result["category"] = "alias_dependency_rows"
        elif child == ("core", "player_external_id"):
            result["category"] = "identity_dependency_rows"
        elif child in FUNCTIONAL:
            expected_column = (
                "qb1_player_id"
                if "qb" in child[1] or "pregame_context" in child[1]
                else "player_id"
            )
            if fk["referencing_columns"] == [expected_column]:
                result["category"] = "functional_dependency_rows"
            else:
                unresolved.append(constraint_key + ":unknown_semantics")
        else:
            unresolved.append(constraint_key + ":unknown_semantics")
        column = quote(fk["referencing_columns"][0])
        statement = text(
            f"SELECT {column} AS target_id, count(*) AS matching_rows "
            f"FROM {quote(child[0])}.{quote(child[1])} "
            f"WHERE {column} IN :ids GROUP BY {column}"
        ).bindparams(bindparam("ids", expanding=True))
        counts = guarded(
            connection,
            lambda statement=statement, target=target: [
                dict(r)
                for r in connection.execute(statement, dict(ids=roots[target][1])).mappings()
            ],
        )
        if counts is None:
            result["diagnostic"] = "DEPENDENCY_SCOPE_UNKNOWN"
            unresolved.append(constraint_key + ":query_failed")
        else:
            by_id = {r["target_id"]: r["matching_rows"] for r in counts}
            result.update(
                coverage_status="INSPECTED",
                counts=[
                    dict(target_id=i, matching_rows=by_id.get(i, 0))
                    for i in sorted(roots[target][1])
                ],
            )
        results.append(result)
    # A declared FK inventory does not establish indirect/composite or RLS completeness.
    rls = guarded(
        connection,
        lambda: connection.execute(
            text("""
        SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relrowsecurity
    """)
        ).scalar_one(),
    )
    if rls is None or rls:
        unresolved.append("row_level_security:unverified")
    proven = prove_empty_statistics_path(
        results,
        dict(
            player_ids=sorted(roots[("core", "player")][1]),
            alias_ids=sorted(roots[("core", "player_external_id")][1]),
        ),
        visibility_verified=rls == 0
        and "catalog:query_failed" not in unresolved
        and "catalog:resource_limit" not in unresolved
        and not any(item.startswith("baseline_fk_missing:") for item in unresolved),
    )
    unresolved = [item for item in unresolved if item not in proven]
    reviewed = {r["surface"]: r for r in review}
    for surface in sorted(SURFACES):
        item = reviewed.get(surface)
        if item is None or item["status"] == "unresolved" or item["limitations"]:
            unresolved.append("non_relational:" + surface)
    # Unknown submitted surfaces cannot be silently treated as covered.
    for item in review:
        if item["surface"] not in SURFACES or item["status"] == "unresolved":
            unresolved.append("non_relational:" + item["surface"])
    return dict(
        verified_relational_dependencies=ordered(results),
        reviewed_non_relational_surfaces=ordered(review),
        unresolved_dependency_surfaces=sorted(set(unresolved)),
    )


def raw_references(connection, source_id, ids, required_seasons=()):
    results = []
    for table, column, namespace, dataset, season in RAW_SURFACES:
        # Identifiers below are internal migration-inspected registry constants.
        statement = text(f"""
            SELECT count(*) AS matching_rows,
              array_agg(DISTINCT d.{season} ORDER BY d.{season}) AS applicable_seasons,
              count(*) FILTER (WHERE r.status='succeeded' AND r.finished_at IS NOT NULL
                  AND r.source_id=d.source_id AND r.dataset_name=:dataset) AS eligible_evidence_rows
            FROM raw.{table} d LEFT JOIN meta.ingestion_run r USING (ingestion_run_id)
            WHERE d.source_id=:source_id AND d.{column} IN :ids
        """).bindparams(bindparam("ids", type_=String(), expanding=True))
        found = guarded(
            connection,
            lambda statement=statement, namespace=namespace, dataset=dataset: dict(
                connection.execute(
                    statement, dict(source_id=source_id, ids=ids[namespace], dataset=dataset)
                )
                .mappings()
                .one()
            ),
        )
        result = dict(
            surface=f"raw.{table}.{column}",
            identifier_namespace=namespace,
            coverage_status="UNKNOWN" if found is None else "INSPECTED",
            matching_rows=None,
            applicable_seasons=None,
            eligible_evidence_rows=None,
            limitations=[
                "RAW references are evidence, not canonical functional dependencies; "
                "run eligibility is not full record/hash validation here."
            ],
        )
        if found is not None:
            result.update(found, applicable_seasons=found["applicable_seasons"] or [])
        results.append(result)
    results.append(inspect_pbp(connection, source_id, set(ids["gsis"]), required_seasons))
    return ordered(results)
