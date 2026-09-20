"""Resolve namespaces without silently merging canonical players."""

from sqlalchemy import text

from nfl_quant.ingestion.nflverse.depth_chart_contract import scalar_text


def resolve_player(store, *, gsis_id=None, espn_id=None):
    """Store provides lookup/create/attach within the caller's transaction."""
    ids = {kind: scalar_text(value) for kind, value in (("gsis", gsis_id), ("espn", espn_id))}
    ids = {kind: value for kind, value in ids.items() if value is not None}
    if not ids:
        return None
    existing = {found for kind, value in ids.items() if (found := store.lookup(kind, value))}
    if len(existing) > 1:
        raise ValueError(f"Conflicting canonical player mappings: {ids} -> {sorted(existing)}")
    player_id = next(iter(existing)) if existing else store.create()
    for kind, value in ids.items():
        store.attach(kind, value, player_id)
    return player_id


class PlayerStore:
    """Database identity operations, serialized by a transaction-scoped advisory lock."""

    def __init__(self, connection):
        self.connection = connection
        # Shared across ingesters, including IDs that do not yet have lockable rows.
        connection.execute(text("SELECT pg_advisory_xact_lock(736241901)"))

    def lookup(self, namespace, external_id):
        return self.connection.execute(
            text("""
            SELECT player_id FROM core.player_external_id
            WHERE namespace = :namespace AND external_id = :external_id
        """),
            {"namespace": namespace, "external_id": external_id},
        ).scalar_one_or_none()

    def create(self):
        return self.connection.execute(
            text("INSERT INTO core.player DEFAULT VALUES RETURNING player_id")
        ).scalar_one()

    def attach(self, namespace, external_id, player_id):
        self.connection.execute(
            text("""
            INSERT INTO core.player_external_id (namespace, external_id, player_id)
            VALUES (:namespace, :external_id, :player_id)
            ON CONFLICT (namespace, external_id) DO NOTHING
        """),
            {"namespace": namespace, "external_id": external_id, "player_id": player_id},
        )
        if self.lookup(namespace, external_id) != player_id:
            raise ValueError(f"Conflicting concurrent player mapping: {namespace}/{external_id}")
