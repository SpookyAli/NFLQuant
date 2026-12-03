"""Complete connected identifier/owner closure, with explicit bounded-scope failure."""

from . import repository
from .contracts import DiscoveryError, ordered

MAX_IDENTIFIERS = 2048
MAX_ITERATIONS = 32
MAX_RECORDS = 10000


def investigate(connection, source_id, seeds):
    ids = {k: set(v) for k, v in seeds.items()}
    players, aliases, records = set(), {}, {}
    complete = False
    for _ in range(MAX_ITERATIONS):
        before = (frozenset(ids["gsis"]), frozenset(ids["espn"]), frozenset(players))
        if sum(map(len, ids.values())) > MAX_IDENTIFIERS:
            break
        try:
            for row in repository.aliases(connection, ids, players):
                aliases[row["player_external_id"]] = row
                players.add(row["player_id"])
                if row["namespace"] in ids:
                    ids[row["namespace"]].add(row["external_id"])
            for row in repository.depth_records(connection, source_id, ids):
                records[(row["era"], row["raw_depth_chart_id"])] = row
                for namespace in ids:
                    if row[f"{namespace}_id"] is not None:
                        ids[namespace].add(row[f"{namespace}_id"])
        except DiscoveryError as exc:
            if exc.code != "CROSSWALK_SCOPE_INCOMPLETE":
                raise
            break
        if len(records) > MAX_RECORDS or len(aliases) > MAX_RECORDS:
            break
        after = (frozenset(ids["gsis"]), frozenset(ids["espn"]), frozenset(players))
        if before == after:
            complete = True
            break
    try:
        owners = repository.bounded(
            connection, repository.PLAYERS, dict(player_ids=sorted(players))
        )
    except DiscoveryError as exc:
        if exc.code != "CROSSWALK_SCOPE_INCOMPLETE":
            raise
        owners, complete = [], False
    diagnostics = [] if complete else ["CROSSWALK_SCOPE_INCOMPLETE"]
    if {r["player_id"] for r in owners} != players:
        diagnostics.append("EXISTING_OWNER_MISMATCH")
    return dict(
        identifiers={k: sorted(v) for k, v in ids.items()},
        aliases=ordered(list(aliases.values())),
        players=ordered(owners),
        records=ordered(list(records.values())),
        diagnostics=diagnostics,
        complete=complete,
    )


def connected(scope, seed, extra_pairs=(), identifier_groups=()):
    """Return candidate-local closure; report inventories remain globally deduplicated."""
    ids = {"gsis": {seed}, "espn": set()}
    selected_aliases, selected_records = [], []
    changed = True
    while changed:
        before = (set(ids["gsis"]), set(ids["espn"]))
        owners = {
            r["player_id"]
            for r in scope["aliases"]
            if r["namespace"] in ids and r["external_id"] in ids[r["namespace"]]
        }
        selected_aliases = [r for r in scope["aliases"] if r["player_id"] in owners]
        for row in selected_aliases:
            if row["namespace"] in ids:
                ids[row["namespace"]].add(row["external_id"])
        # A distinct-person record can connect two investigated GSIS identifiers
        # without asserting any ESPN pair or same-person alias relationship.
        for group in identifier_groups:
            if any(ids[k] & group[k] for k in ids):
                for k in ids:
                    ids[k].update(group[k])
        for gsis, espn in [(r["gsis_id"], r["espn_id"]) for r in scope["records"]] + list(
            extra_pairs
        ):
            if gsis in ids["gsis"] or espn in ids["espn"]:
                if gsis is not None:
                    ids["gsis"].add(gsis)
                if espn is not None:
                    ids["espn"].add(espn)
        changed = before != (ids["gsis"], ids["espn"])
    selected_records = [
        r for r in scope["records"] if r["gsis_id"] in ids["gsis"] or r["espn_id"] in ids["espn"]
    ]
    return dict(
        identifiers={k: sorted(v) for k, v in ids.items()},
        aliases=selected_aliases,
        records=selected_records,
    )
