"""Read-only preflight and separately approved atomic identity writes."""

from datetime import UTC, datetime

from sqlalchemy import text

from nfl_quant.core.players.identity import PlayerStore
from nfl_quant.core.players.synchronization.plan import build_plan, validate_approval
from nfl_quant.core.players.synchronization.source import load_inputs
from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse.repository import create_ingestion_run, mark_ingestion_succeeded

AUDIT_DATASET = "player_identity_sync_v1"
AUDIT_SQL = text("""
SELECT ingestion_run_id, parameters, finished_at FROM meta.ingestion_run
WHERE source_id = :source_id AND dataset_name = 'player_identity_sync_v1'
  AND status = 'succeeded' AND finished_at IS NOT NULL
  AND parameters->>'plan_fingerprint' = :plan_fingerprint
  AND parameters->>'approval_fingerprint' = :approval_fingerprint
ORDER BY ingestion_run_id
""")
AUDIT_PARAMETERS_SQL = text("""
UPDATE meta.ingestion_run SET parameters = CAST(:parameters AS jsonb)
WHERE ingestion_run_id = :run_id AND dataset_name = 'player_identity_sync_v1' AND status = 'running'
""")


def current_plan(connection, plan):
    inputs = load_inputs(connection, plan["source_id"], plan["selections"])
    return build_plan(inputs, plan["candidate_filter"])


def preflight(engine, *, source_id, selections, candidate_ids=None):
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            return build_plan(load_inputs(connection, source_id, selections), candidate_ids)


def _verify_effects(current, outcomes):
    candidates = {c["gsis_id"]: c for c in current["candidates"]}
    if set(candidates) != set(outcomes):
        raise ValueError("Previously applied candidate set changed")
    for gid, player_id in outcomes.items():
        candidate = candidates[gid]
        if candidate["state"] != "already_mapped" or candidate["player_id"] != player_id:
            raise ValueError("Current ownership differs from exact approved outcome")


def apply_plan(engine, plan, approval):
    """Use existing identity lock, revalidate, then atomically apply approved effects.

    Successful audit bookkeeping is in the same transaction as identity inserts.
    Failure rolls it all back. No failed audit row is invented after rollback.
    """
    approval_hash = validate_approval(plan, approval)
    started_at = datetime.now(UTC)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="READ COMMITTED")
        with connection.begin():
            store = PlayerStore(connection)  # Lock BEFORE current-state reads or mutations.
            current = current_plan(connection, plan)
            if (
                current["snapshot_fingerprint"] != plan["snapshot_fingerprint"]
                or current["diagnostics"]
            ):
                raise ValueError(
                    "Pinned source/crosswalk/game/team evidence changed; refresh approval"
                )
            audits = (
                connection.execute(
                    AUDIT_SQL,
                    dict(
                        source_id=plan["source_id"],
                        plan_fingerprint=plan["plan_fingerprint"],
                        approval_fingerprint=approval_hash,
                    ),
                )
                .mappings()
                .all()
            )
            if len(audits) > 1:
                raise ValueError("Ambiguous prior synchronization audit")
            if audits:
                previous = audits[0]["parameters"]
                if (
                    previous.get("plan_fingerprint") != plan["plan_fingerprint"]
                    or previous.get("approval_fingerprint") != approval_hash
                    or previous.get("selections") != plan["selections"]
                    or previous.get("after_identity_fingerprint")
                    != build_source_record_hash({"mappings": current["identity_state"]})
                ):
                    raise ValueError("Current identity evidence differs from recorded application")
                _verify_effects(current, previous["outcomes"])
                return dict(
                    source_id=plan["source_id"],
                    selections=plan["selections"],
                    plan_fingerprint=plan["plan_fingerprint"],
                    approval_reference=approval["review_id"],
                    audit_run_id=audits[0]["ingestion_run_id"],
                    previously_applied=True,
                    mapped_existing_noops=len(current["candidates"]),
                    gsis_attached_to_existing_players=0,
                    new_canonical_players=0,
                    new_gsis_links=0,
                    blocked=0,
                    source_rows_affected=sum(c["affected_rows"] for c in current["candidates"]),
                    outcomes=previous["outcomes"],
                    reconciliation=current["counts"],
                    transaction_committed=True,
                )
            if current["plan_fingerprint"] != plan["plan_fingerprint"]:
                raise ValueError("Stale identity preconditions; refresh approval")
            noops = attached = created = links = 0
            outcomes = {}
            for candidate in plan["candidates"]:
                gid, action = candidate["gsis_id"], candidate["proposed_action"]
                existing = store.lookup("gsis", gid)
                if action == "NO_OP":
                    if existing != candidate["player_id"]:
                        raise ValueError("Existing mapping changed after validation")
                    player_id = existing
                    noops += 1
                else:
                    if existing is not None:
                        raise ValueError("Unrecorded existing GSIS mapping; refresh approval")
                    if action == "ATTACH_EXISTING":
                        player_id = candidate["player_id"]
                        attached += 1
                    elif action == "CREATE_GSIS_ONLY":
                        player_id = store.create()
                        created += 1
                    else:
                        raise ValueError("Blocked action")
                    store.attach("gsis", gid, player_id)
                    links += 1
                if store.lookup("gsis", gid) != player_id:
                    raise ValueError("Post-write mapping verification failed")
                outcomes[gid] = player_id
            after = current_plan(connection, plan)
            if (
                after["snapshot_fingerprint"] != plan["snapshot_fingerprint"]
                or after["diagnostics"]
            ):
                raise ValueError("Source evidence changed during apply")
            _verify_effects(after, outcomes)
            before_mappings = {
                (r["namespace"], r["external_id"]): r["player_id"]
                for r in current["identity_state"]
            }
            after_mappings = {
                (r["namespace"], r["external_id"]): r["player_id"] for r in after["identity_state"]
            }
            expected = dict(before_mappings)
            expected.update({("gsis", gid): pid for gid, pid in outcomes.items()})
            if after_mappings != expected:
                raise ValueError("Unexpected alias/ownership mutation during apply")
            audit_id = None
            affected = sum(c["affected_rows"] for c in plan["candidates"])
            if links:
                audit_id = create_ingestion_run(
                    connection,
                    source_id=plan["source_id"],
                    dataset_name=AUDIT_DATASET,
                    seasons=[s["season"] for s in plan["selections"]],
                    started_at=started_at,
                )
                parameters = dict(
                    seasons=[s["season"] for s in plan["selections"]],
                    selections=plan["selections"],
                    plan_fingerprint=plan["plan_fingerprint"],
                    approval_fingerprint=approval_hash,
                    review_id=approval["review_id"],
                    outcomes=outcomes,
                    new_canonical_players=created,
                    new_gsis_links=links,
                    gsis_attached_to_existing_players=attached,
                    after_identity_fingerprint=build_source_record_hash(
                        {"mappings": after["identity_state"]}
                    ),
                )
                connection.execute(
                    AUDIT_PARAMETERS_SQL,
                    dict(run_id=audit_id, parameters=canonical_json(parameters)),
                )
                mark_ingestion_succeeded(
                    connection,
                    ingestion_run_id=audit_id,
                    records_extracted=affected,
                    records_inserted=links,
                    finished_at=datetime.now(UTC),
                )
            result = dict(
                source_id=plan["source_id"],
                selections=plan["selections"],
                plan_fingerprint=plan["plan_fingerprint"],
                approval_reference=approval["review_id"],
                audit_run_id=audit_id,
                previously_applied=False,
                mapped_existing_noops=noops,
                gsis_attached_to_existing_players=attached,
                new_canonical_players=created,
                new_gsis_links=links,
                source_rows_affected=affected,
                blocked=0,
                outcomes=outcomes,
                reconciliation=after["counts"],
                transaction_committed=True,
            )
        # Return only after the context manager successfully commits.
    return result
