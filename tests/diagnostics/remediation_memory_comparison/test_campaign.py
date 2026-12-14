"""Real filesystem reservations and the actual contained synthetic campaign ledger."""

import copy
import json
from contextlib import contextmanager

import pytest

from nfl_quant.diagnostics.remediation_memory_comparison import campaign, receipts
from nfl_quant.diagnostics.remediation_memory_comparison.contracts import ContractError
from nfl_quant.diagnostics.remediation_profiling.artifacts import diagnostic_digest, write_json


@contextmanager
def changed(path, transform):
    before = path.read_bytes()
    try:
        value = json.loads(before)
        transform(value)
        path.write_text(json.dumps(value), encoding="utf-8")
        yield
    finally:
        path.write_bytes(before)


@pytest.fixture
def empty(manifest, tmp_path):
    path = tmp_path / "input.json"
    write_json(path, manifest)
    root = tmp_path / "campaign"
    campaign.create(path, root)
    return root


@pytest.mark.parametrize(
    "arm,index", [("candidate", 1), ("candidate", 2), ("original", 4), ("candidate", 6)]
)
def test_actual_out_of_order_skipped_or_wrong_arm_reservation(empty, manifest, arm, index):
    with campaign.ownership(empty), pytest.raises(ContractError):
        campaign.reserve(empty, manifest, arm, index)
    assert list((empty / "attempts").iterdir()) == []


def test_concurrent_owner_is_excluded_without_removing_winner_lock(empty):
    with campaign.ownership(empty):
        original = (empty / "_campaign.lock").read_bytes()
        with pytest.raises(FileExistsError):
            with campaign.ownership(empty):
                pytest.fail("Second owner acquired campaign")
        assert (empty / "_campaign.lock").read_bytes() == original


@pytest.mark.parametrize("finish", [False, True])
@pytest.mark.parametrize("next_arm,next_index", [("original", 1), ("candidate", 2)])
def test_interrupted_or_failed_attempt_blocks_replacement_and_progress(
    empty, manifest, finish, next_arm, next_index
):
    with campaign.ownership(empty):
        attempt = campaign.reserve(empty, manifest, "original", 1)
        if finish:
            campaign.finish(empty, attempt, None)
    original = (empty / "attempts/01/attempt.json").read_bytes()
    with campaign.ownership(empty), pytest.raises((ContractError, OSError)):
        campaign.reserve(empty, manifest, next_arm, next_index)
    assert (empty / "attempts/01/attempt.json").read_bytes() == original
    if finish:
        assert json.loads((empty / "attempts/01/terminal.json").read_text())["eligible"] is False


def test_actual_complete_campaign_has_chained_chronology(completed):
    record, _, attempts, predecessor = campaign.attempts(completed.campaign)
    assert (
        len(attempts) == 6
        and predecessor["receipt_fingerprint"] == completed.receipts[-1]["receipt_fingerprint"]
    )
    assert len({a["attempt_id"] for a, _ in attempts}) == 6
    for index, (attempt, terminal) in enumerate(attempts):
        assert attempt["ordinal"] == index + 1
        assert terminal["duration_seconds"] >= completed.receipts[index]["metrics"]["discovery"]
        if index:
            assert (
                attempt["predecessor"]["receipt_fingerprint"]
                == attempts[index - 1][1]["receipt_fingerprint"]
            )
    assert record["review"] is None  # Never an accepted live campaign.


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_predecessor",
        "predecessor",
        "cross_campaign",
        "unregistered",
        "manifest",
        "incomplete",
    ],
)
def test_registered_campaign_cannot_select_or_substitute_evidence(completed, mutation):
    root = completed.campaign
    if mutation == "missing_predecessor":
        path = root / "attempts/01/terminal.json"
        saved = path.read_bytes()
        path.unlink()
        try:
            with pytest.raises(OSError):
                receipts.compare(root)
        finally:
            path.write_bytes(saved)
        return
    if mutation == "manifest":
        path = root / "manifest.json"

        def transform(v):
            v.update(mode="detailed")
    elif mutation == "incomplete":
        # Verify a distinct registered empty campaign rather than a favorable receipt subset.
        with pytest.raises(ContractError):
            receipts.compare(completed.paths[:4])
        return
    else:
        path = root / "attempts/06/attempt.json"

        def transform(v):
            if mutation == "predecessor":
                v["predecessor"]["receipt_fingerprint"] = "0" * 64
            elif mutation == "cross_campaign":
                v["campaign_id"] = "0" * 32
            else:
                v["output"] = str(root / "unregistered")

    with changed(path, transform), pytest.raises((ContractError, OSError)):
        receipts.compare(root)


def test_duplicate_ordinal_and_consumed_identity_cannot_run_again(completed, manifest):
    for arm, index in (("original", 1), ("candidate", 6)):
        with campaign.ownership(completed.campaign), pytest.raises(ContractError):
            campaign.reserve(completed.campaign, manifest, arm, index)


def test_chronology_is_checked_from_recorded_clocks(completed):
    root = completed.campaign
    a_path, t_path = root / "attempts/06/attempt.json", root / "attempts/06/terminal.json"
    a_saved, t_saved = a_path.read_bytes(), t_path.read_bytes()
    try:
        attempt = json.loads(a_saved)
        terminal = json.loads(t_saved)
        attempt["start"] = copy.deepcopy(
            json.loads((root / "attempts/01/attempt.json").read_text())["start"]
        )
        terminal["attempt_digest"] = diagnostic_digest(attempt)
        terminal["duration_seconds"] = terminal["end"]["monotonic"] - attempt["start"]["monotonic"]
        a_path.write_text(json.dumps(attempt))
        t_path.write_text(json.dumps(terminal))
        with pytest.raises(ContractError, match="CHRONOLOGY"):
            campaign._records(root)
    finally:
        a_path.write_bytes(a_saved)
        t_path.write_bytes(t_saved)


def test_stale_ownership_marker_is_never_recovered(empty):
    path = empty / "_campaign.lock"
    path.write_text('{"token":"old-owner"}')
    with pytest.raises(FileExistsError):
        with campaign.ownership(empty):
            pytest.fail("Recovered stale marker")
    assert path.read_text() == '{"token":"old-owner"}'


def test_complete_protocol_cannot_be_inferred_from_empty_campaign(empty):
    with pytest.raises(ContractError, match="INCOMPLETE_PROTOCOL"):
        receipts.compare(empty)


def test_campaign_identity_cannot_be_registered_again_at_another_output(empty, tmp_path):
    value = json.loads((empty / "campaign.json").read_text())
    with pytest.raises(FileExistsError):
        campaign.create(
            empty / "manifest.json",
            tmp_path / "replacement-campaign",
            campaign_id=value["campaign_id"],
        )


def test_another_context_cannot_use_the_current_owners_reservation_lock(empty, manifest):
    from contextvars import Context

    with campaign.ownership(empty), pytest.raises(ContractError, match="OWNERSHIP_REQUIRED"):
        Context().run(lambda: campaign.reserve(empty, manifest, "original", 1))


def test_authorization_digest_cannot_be_consumed_twice_in_underlying_records(completed):
    root = completed.campaign
    paths = [
        root / "attempts/01/attempt.json",
        root / "attempts/01/terminal.json",
        root / "attempts/02/attempt.json",
    ]
    saved = {p: p.read_bytes() for p in paths}
    try:
        first, terminal, second = [json.loads(saved[p]) for p in paths]
        first["authorization"]["authorization_digest"] = "a" * 64
        terminal["attempt_digest"] = diagnostic_digest(first)
        second["predecessor"] = dict(
            attempt_id=first["attempt_id"],
            attempt_digest=diagnostic_digest(first),
            receipt_fingerprint=terminal["receipt_fingerprint"],
            terminal_digest=diagnostic_digest(terminal),
        )
        second["authorization"]["authorization_digest"] = "a" * 64
        for p, v in zip(paths, (first, terminal, second), strict=True):
            p.write_text(json.dumps(v))
        with pytest.raises(ContractError, match="AUTHORIZATION_ALREADY_CONSUMED"):
            campaign._records(root)
    finally:
        for p, value in saved.items():
            p.write_bytes(value)
