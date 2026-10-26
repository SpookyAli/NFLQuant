"""Explicit approvals, existing PlayerStore SQL, audit-backed idempotency and rollback."""

import copy

import pytest

from nfl_quant.core.players.synchronization import service

from .conftest import A, B, Engine, approval_for, crosswalk, data, plan_for, raw


def test_approved_create_repeat_and_audit(engine):
    plan = plan_for(engine)
    approval = approval_for(plan)
    result = service.apply_plan(engine, plan, approval)
    assert result["new_canonical_players"] == result["new_gsis_links"] == 1
    assert result["transaction_committed"] and result["reconciliation"]["unmapped_rows"] == 0
    assert engine.options[-1] == dict(isolation_level="READ COMMITTED")
    saved = copy.deepcopy((engine.inputs, engine.audits))
    second = service.apply_plan(engine, plan, approval)
    assert (
        second["previously_applied"]
        and second["new_canonical_players"] == second["new_gsis_links"] == 0
    )
    assert saved == (engine.inputs, engine.audits)
    sql = [" ".join(str(s).split()) for s, _ in engine.calls]
    lock = sql.index("SELECT pg_advisory_xact_lock(736241901)")
    assert lock < next(i for i, s in enumerate(sql) if s.startswith("INSERT"))


def test_attach_existing_only(engine):
    engine.inputs["crosswalk"] = [crosswalk()]
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
    plan = plan_for(engine)
    result = service.apply_plan(engine, plan, approval_for(plan))
    assert result["gsis_attached_to_existing_players"] == 1 and result["new_canonical_players"] == 0
    assert engine.inputs["players"] == [7]
    assert result["outcomes"] == {A: 7}
    repeat = service.apply_plan(engine, plan, approval_for(plan))
    assert repeat["new_gsis_links"] == repeat["new_canonical_players"] == 0


def test_new_reverse_evidence_invalidates_pending_approval(engine):
    engine.inputs["crosswalk"] = [crosswalk()]
    plan = plan_for(engine)
    approval = approval_for(plan)
    engine.inputs["crosswalk"].append(crosswalk(B, index=2))
    refreshed = plan_for(engine)
    assert refreshed["snapshot_fingerprint"] != plan["snapshot_fingerprint"]
    assert refreshed["plan_fingerprint"] != plan["plan_fingerprint"]
    saved = copy.deepcopy(engine.inputs)
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval)
    assert engine.inputs == saved and not engine.audits


def test_existing_mapping_noop_has_no_metadata_writes(engine):
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [dict(namespace="gsis", external_id=A, player_id=7)]
    plan = plan_for(engine)
    start = len(engine.calls)
    result = service.apply_plan(engine, plan, approval_for(plan))
    assert result["mapped_existing_noops"] == 1 and result["new_gsis_links"] == 0
    assert all(str(s).lstrip().startswith("SELECT") for s, _ in engine.calls[start:])
    assert not engine.audits


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "fingerprint",
        "unknown",
        "duplicate",
        "action",
        "target",
        "risk",
        "review",
        "basis",
        "reject",
        "extra",
        "decision_missing",
    ],
)
def test_invalid_approval_before_any_transaction(engine, mutation):
    plan = plan_for(engine)
    approval = approval_for(plan)
    if mutation == "missing":
        approval = None
    elif mutation == "fingerprint":
        approval["plan_fingerprint"] = "0" * 64
    elif mutation == "unknown":
        approval["decisions"][0]["gsis_id"] = B
    elif mutation == "duplicate":
        approval["decisions"] *= 2
    elif mutation == "action":
        approval["decisions"][0]["action"] = "ATTACH_EXISTING"
    elif mutation == "target":
        approval["decisions"][0]["player_id"] = 7
    elif mutation == "risk":
        approval["decisions"][0]["acknowledge_espn_duplicate_risk"] = False
    elif mutation == "review":
        approval["review_id"] = ""
    elif mutation == "basis":
        approval["decisions"][0]["evidence_basis"] = ""
    elif mutation == "reject":
        approval["decisions"][0]["decision"] = "reject"
    elif mutation == "extra":
        approval["authorize_all"] = True
    elif mutation == "decision_missing":
        approval["decisions"] = []
    saved = copy.deepcopy(engine.inputs)
    before = len(engine.calls)
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval)
    assert len(engine.calls) == before and engine.inputs == saved


@pytest.mark.parametrize(
    "change", ["mapping", "crosswalk", "candidate", "source", "target_removed"]
)
def test_stale_preconditions_no_writes(engine, change):
    plan = plan_for(engine)
    approval = approval_for(plan)
    if change == "mapping":
        engine.inputs["players"] = [7]
        engine.inputs["mappings"] = [dict(namespace="gsis", external_id=A, player_id=7)]
    elif change == "crosswalk":
        engine.inputs["crosswalk"] = [crosswalk()]
    elif change == "candidate":
        row = raw(B, 2)
        engine.inputs["rows"].append(row)
        engine.inputs["runs"][0]["records_extracted"] = 2
    elif change == "source":
        engine.inputs["rows"][0]["source_record_hash"] = "f" * 64
    elif change == "target_removed":
        engine.inputs["crosswalk"] = [crosswalk()]
        engine.inputs["players"] = [7]
        engine.inputs["mappings"] = [dict(namespace="espn", external_id="123", player_id=7)]
        plan = plan_for(engine)
        approval = approval_for(plan)
        engine.inputs["players"] = []
    saved = copy.deepcopy(engine.inputs)
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval)
    assert engine.inputs == saved and not engine.audits


@pytest.mark.parametrize("fail", ["second_attach", "audit"])
def test_midbatch_rollback_no_orphans(fail):
    engine = Engine(data([raw(A, 1), raw(B, 2)]))
    plan = plan_for(engine)
    approval = approval_for(plan)
    if fail == "second_attach":
        engine.fail_attach = B
    else:
        engine.fail_audit = True
    with pytest.raises(RuntimeError):
        service.apply_plan(engine, plan, approval)
    assert engine.inputs["players"] == [] and engine.inputs["mappings"] == [] and not engine.audits


def test_post_apply_contradiction_not_harmless(engine):
    plan = plan_for(engine)
    approval = approval_for(plan)
    service.apply_plan(engine, plan, approval)
    engine.inputs["players"].append(7)
    engine.inputs["mappings"][0]["player_id"] = 7
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval)


def test_tampered_plan_and_explicit_smaller_batch(engine):
    engine.inputs = data([raw(A, 1), raw(B, 2)])
    plan = plan_for(engine, [A])
    altered = copy.deepcopy(plan)
    altered["candidates"][0]["player_id"] = 4
    with pytest.raises(ValueError):
        service.apply_plan(engine, altered, approval_for(plan))
    result = service.apply_plan(engine, plan, approval_for(plan))
    assert result["new_canonical_players"] == 1 and result["reconciliation"]["unmapped_rows"] == 1
    assert all(r["external_id"] != B for r in engine.inputs["mappings"])


def test_anonymous_and_conflict_never_onboard(engine):
    engine.inputs = data([raw(None, 1)])
    plan = plan_for(engine)
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval_for(plan))
    engine.inputs = data()
    engine.inputs["crosswalk"] = [crosswalk()]
    engine.inputs["players"] = [7, 8]
    engine.inputs["mappings"] = [
        dict(namespace="gsis", external_id=A, player_id=7),
        dict(namespace="espn", external_id="123", player_id=8),
    ]
    plan = plan_for(engine)
    with pytest.raises(ValueError):
        service.apply_plan(engine, plan, approval_for(plan))
