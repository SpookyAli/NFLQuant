"""Exclusive, append-only six-attempt campaign custody; no retries or stale recovery."""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from nfl_quant.diagnostics.remediation_profiling.artifacts import diagnostic_digest

from .authority import authorization, exclusive_json, identifier, output_path, reviewed
from .bindings import validate
from .contracts import ORDER, exact, number, ordinal, require
from .contracts import load_json as read_json
from .environment import clock

CAMPAIGN = "remediation_memory_comparison_campaign_v1"
ATTEMPT = "remediation_memory_comparison_attempt_v1"
PROTOCOL_VERSION = "memory_comparison_six_arm_v1"
_OWNER = ContextVar("memory_comparison_campaign_owner", default=None)


def utc(value):
    require(isinstance(value, str), "CHRONOLOGY_INVALID")
    stamp = datetime.fromisoformat(value)
    require(
        stamp.tzinfo is not None and stamp.utcoffset() == UTC.utcoffset(stamp),
        "CHRONOLOGY_INVALID",
    )
    return stamp


def create(manifest_path, output, *, campaign_id=None, review=None):
    manifest = read_json(manifest_path)
    binding = validate(manifest)
    campaign_id = identifier(campaign_id or uuid4().hex)
    require(manifest["purpose"] != "synthetic" or review is None, "SYNTHETIC_REVIEW_INVALID")
    accepted = reviewed(manifest, campaign_id, review) if manifest["purpose"] == "live" else None
    output = output_path(output, manifest)
    record = dict(
        contract=CAMPAIGN,
        campaign_id=campaign_id,
        manifest_digest=binding,
        purpose=manifest["purpose"],
        mode=manifest["mode"],
        protocol_version=PROTOCOL_VERSION,
        order=ORDER,
        limits=manifest["limits"],
        review=accepted,
        output_root=str(output),
        created=clock(),
    )
    registry = Path(manifest["settings_root"]) / "tmp/_remediation_memory_campaigns"
    registry.mkdir(parents=True, exist_ok=True)
    require(
        registry.resolve().is_relative_to(Path(manifest["settings_root"]) / "tmp"),
        "CAMPAIGN_REGISTRY_INVALID",
    )
    exclusive_json(
        registry / (campaign_id + ".json"),
        dict(
            contract=CAMPAIGN,
            campaign_id=campaign_id,
            campaign_digest=diagnostic_digest(record),
            output_root=str(output),
        ),
    )
    output.mkdir(exist_ok=False)
    exclusive_json(output / "manifest.json", manifest)
    exclusive_json(output / "campaign.json", record)
    (output / "attempts").mkdir()
    return record


def load(root):
    root = Path(root).resolve(strict=True)
    require(not root.is_symlink(), "CAMPAIGN_PATH_INVALID")
    value = read_json(root / "campaign.json")
    manifest = read_json(root / "manifest.json")
    exact(
        value,
        (
            "contract",
            "campaign_id",
            "manifest_digest",
            "purpose",
            "mode",
            "protocol_version",
            "order",
            "limits",
            "review",
            "output_root",
            "created",
        ),
    )
    identifier(value["campaign_id"])
    require(
        value["contract"] == CAMPAIGN
        and value["protocol_version"] == PROTOCOL_VERSION
        and value["order"] == ORDER
        and value["manifest_digest"] == validate(manifest)
        and value["purpose"] == manifest["purpose"]
        and value["mode"] == manifest["mode"]
        and value["limits"] == manifest["limits"]
        and value["output_root"] == str(root),
        "CAMPAIGN_BINDING_CHANGED",
    )
    registry = (
        Path(manifest["settings_root"])
        / "tmp/_remediation_memory_campaigns"
        / (value["campaign_id"] + ".json")
    )
    require(
        read_json(registry)
        == dict(
            contract=CAMPAIGN,
            campaign_id=value["campaign_id"],
            campaign_digest=diagnostic_digest(value),
            output_root=str(root),
        ),
        "CAMPAIGN_REGISTRATION_CHANGED",
    )
    utc(value["created"]["utc"])
    number(value["created"]["monotonic"])
    output_path(root, manifest)
    return value, manifest


@contextmanager
def ownership(root):
    root = Path(root).resolve(strict=True)
    token = uuid4().hex
    path = root / "_campaign.lock"
    exclusive_json(path, dict(token=token))
    context = _OWNER.set((str(root), token))
    try:
        yield
    finally:
        _OWNER.reset(context)
        # Only our own, still-exact lock may be released. An interrupted owner leaves it.
        require(read_json(path) == dict(token=token), "CAMPAIGN_OWNERSHIP_UNCERTAIN")
        path.unlink()


def _records(root, *, before=None):
    root = Path(root).resolve(strict=True)
    campaign, manifest = load(root)
    directories = sorted((root / "attempts").iterdir())
    require(len(directories) <= 6, "CAMPAIGN_ATTEMPT_POPULATION_INVALID")
    if before is not None:
        require(
            [p.name for p in directories] == [f"{i:02d}" for i in range(1, before + 1)],
            "CAMPAIGN_ORDER_INVALID",
        )
        directories = directories[: before - 1]
    previous, prior_end, seen, consumed = None, campaign["created"], set(), set()
    records = []
    for index, directory in enumerate(directories, 1):
        require(
            directory.name == f"{index:02d}" and directory.is_dir() and not directory.is_symlink(),
            "CAMPAIGN_ORDER_INVALID",
        )
        attempt = read_json(directory / "attempt.json")
        terminal = read_json(directory / "terminal.json")  # Missing/partial evidence fails closed.
        exact(
            attempt,
            (
                "contract",
                "campaign_id",
                "campaign_digest",
                "manifest_digest",
                "attempt_id",
                "run_id",
                "arm",
                "ordinal",
                "predecessor",
                "output",
                "start",
                "authorization",
                "owner_digest",
            ),
        )
        ordinal(attempt["arm"], attempt["ordinal"])
        identifier(attempt["attempt_id"])
        require(
            attempt["contract"] == ATTEMPT
            and attempt["campaign_id"] == campaign["campaign_id"]
            and attempt["campaign_digest"] == diagnostic_digest(campaign)
            and attempt["manifest_digest"] == campaign["manifest_digest"]
            and attempt["ordinal"] == index
            and attempt["predecessor"] == previous
            and attempt["run_id"] == attempt["attempt_id"]
            and attempt["run_id"] not in seen
            and attempt["output"] == str(directory / "run"),
            "CAMPAIGN_ATTEMPT_BINDING_INVALID",
        )
        seen.add(attempt["run_id"])
        auth = attempt["authorization"]
        if auth["authorization_digest"] is not None:
            require(auth["authorization_digest"] not in consumed, "AUTHORIZATION_ALREADY_CONSUMED")
            consumed.add(auth["authorization_digest"])
        exact(
            terminal,
            (
                "attempt_digest",
                "attempt_id",
                "end",
                "duration_seconds",
                "receipt_fingerprint",
                "status",
                "eligible",
            ),
        )
        require(
            terminal["attempt_digest"] == diagnostic_digest(attempt)
            and terminal["attempt_id"] == attempt["attempt_id"],
            "CAMPAIGN_TERMINAL_CHANGED",
        )
        start, end = attempt["start"], terminal["end"]
        require(
            utc(prior_end["utc"]) <= utc(start["utc"]) <= utc(end["utc"])
            and prior_end["monotonic"] <= start["monotonic"] <= end["monotonic"]
            and abs(
                number(terminal["duration_seconds"], positive=False)
                - (end["monotonic"] - start["monotonic"])
            )
            < 1e-6,
            "CAMPAIGN_CHRONOLOGY_INVALID",
        )
        require(
            terminal["eligible"] is True and terminal["status"] == "COMPLETE",
            "CAMPAIGN_PRIOR_ATTEMPT_INELIGIBLE",
        )
        previous = dict(
            attempt_id=attempt["attempt_id"],
            attempt_digest=diagnostic_digest(attempt),
            receipt_fingerprint=terminal["receipt_fingerprint"],
            terminal_digest=diagnostic_digest(terminal),
        )
        prior_end = end
        records.append((attempt, terminal))
    return campaign, manifest, records, previous


def attempts(root):
    value = _records(root)
    from .receipts import verify

    for attempt, terminal in value[2]:
        receipt = verify(Path(attempt["output"]))
        require(
            receipt["complete"] is True
            and receipt["receipt_fingerprint"] == terminal["receipt_fingerprint"],
            "CAMPAIGN_RECEIPT_CHANGED",
        )
    return value


def reserve(root, manifest, arm, index, *, attempt_id=None, config=None):
    # Caller must hold ownership across reservation, measurement and terminal publication.
    root = Path(root).resolve(strict=True)
    require((root / "_campaign.lock").is_file(), "CAMPAIGN_OWNERSHIP_REQUIRED")
    owner = _OWNER.get()
    require(
        owner is not None
        and owner[0] == str(root)
        and read_json(root / "_campaign.lock") == dict(token=owner[1]),
        "CAMPAIGN_OWNERSHIP_REQUIRED",
    )
    campaign, registered, records, previous = attempts(root)
    require(
        diagnostic_digest(registered) == diagnostic_digest(manifest), "CAMPAIGN_MANIFEST_CHANGED"
    )
    ordinal(arm, index)
    require(index == len(records) + 1, "CAMPAIGN_NEXT_ORDINAL_REQUIRED")
    attempt_id = identifier(attempt_id or uuid4().hex)
    require(all(a["attempt_id"] != attempt_id for a, _ in records), "CAMPAIGN_ATTEMPT_REUSED")
    public = authorization(manifest, config, campaign, attempt_id, arm, index)
    require(
        public["authorization_digest"] is None
        or all(
            a["authorization"]["authorization_digest"] != public["authorization_digest"]
            for a, _ in records
        ),
        "AUTHORIZATION_ALREADY_CONSUMED",
    )
    directory = root / "attempts" / f"{index:02d}"
    directory.mkdir(exist_ok=False)  # Interrupted/partial reservation is never replaced.
    attempt = dict(
        contract=ATTEMPT,
        campaign_id=campaign["campaign_id"],
        campaign_digest=diagnostic_digest(campaign),
        manifest_digest=diagnostic_digest(manifest),
        attempt_id=attempt_id,
        run_id=attempt_id,
        arm=arm,
        ordinal=index,
        predecessor=previous,
        output=str(directory / "run"),
        start=clock(),
        authorization=public,
        owner_digest=diagnostic_digest(dict(token=owner[1])),
    )
    exclusive_json(directory / "attempt.json", attempt)
    return attempt


def finish(root, attempt, receipt):
    directory = Path(root) / "attempts" / f"{attempt['ordinal']:02d}"
    require(read_json(directory / "attempt.json") == attempt, "CAMPAIGN_RESERVATION_CHANGED")
    end = clock()
    terminal = dict(
        attempt_digest=diagnostic_digest(attempt),
        attempt_id=attempt["attempt_id"],
        end=end,
        duration_seconds=end["monotonic"] - attempt["start"]["monotonic"],
        receipt_fingerprint=receipt["receipt_fingerprint"] if receipt else None,
        status=receipt["status"] if receipt else "INTERRUPTED_OR_FAILED",
        eligible=receipt is not None and receipt["complete"] is True,
    )
    exclusive_json(directory / "terminal.json", terminal)
    return terminal


def check_receipt(root, receipt):
    attempt = read_json(Path(root) / "attempt.json")
    campaign_root = Path(attempt["output"]).parents[2]
    campaign, _ = load(campaign_root)
    directory = campaign_root / "attempts" / f"{attempt['ordinal']:02d}"
    require(
        str(Path(root).resolve()) == attempt["output"]
        and read_json(directory / "attempt.json") == attempt
        and receipt["attempt_digest"] == diagnostic_digest(attempt)
        and receipt["campaign_digest"] == diagnostic_digest(campaign),
        "UNREGISTERED_RECEIPT",
    )
    terminal = read_json(directory / "terminal.json")
    require(
        terminal["attempt_id"] == attempt["attempt_id"]
        and utc(attempt["start"]["utc"]) <= utc(terminal["end"]["utc"])
        and number(terminal["end"]["monotonic"]) >= number(attempt["start"]["monotonic"])
        and abs(
            number(terminal["duration_seconds"], positive=False)
            - (terminal["end"]["monotonic"] - attempt["start"]["monotonic"])
        )
        < 1e-6,
        "CAMPAIGN_CHRONOLOGY_INVALID",
    )
    require(
        terminal["attempt_digest"] == diagnostic_digest(attempt)
        and terminal["receipt_fingerprint"] == receipt["receipt_fingerprint"]
        and terminal["status"] == receipt["status"]
        and terminal["eligible"] is receipt["complete"],
        "CAMPAIGN_RECEIPT_CHANGED",
    )


def active(root, attempt, manifest):
    root = Path(root).resolve(strict=True)
    require((root / "_campaign.lock").is_file(), "CAMPAIGN_OWNERSHIP_REQUIRED")
    require(
        attempt["owner_digest"] == diagnostic_digest(read_json(root / "_campaign.lock")),
        "CAMPAIGN_OWNER_CHANGED",
    )
    campaign, registered, records, predecessor = _records(root, before=attempt["ordinal"])
    # The reservation fully reverified prior outcomes under exclusive ownership. At each
    # later startup gate verify their unchanged seals/artifact bytes and bound chain; the
    # final campaign verifier independently reconstructs all outcomes again. No public skip.
    from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum

    from .contracts import CONTRACT
    from .receipts import verify_inventory

    for prior, terminal in records:
        output = Path(prior["output"])
        receipt = read_json(output / "receipt.json")
        body = {k: v for k, v in receipt.items() if k != "receipt_fingerprint"}
        require(
            diagnostic_digest(body)
            == receipt["receipt_fingerprint"]
            == terminal["receipt_fingerprint"]
            and receipt["contract"] == CONTRACT
            and receipt["complete"] is True
            and receipt["status"] == "COMPLETE"
            and receipt["campaign_digest"] == diagnostic_digest(campaign)
            and receipt["attempt_digest"] == diagnostic_digest(prior)
            and receipt["artifact_inventory_sha256"]
            == checksum(output / "artifact_inventory.json"),
            "PREDECESSOR_RECEIPT_CHANGED",
        )
        verify_inventory(output)
    directory = root / "attempts" / f"{attempt['ordinal']:02d}"
    require(
        read_json(directory / "attempt.json") == attempt
        and not (directory / "terminal.json").exists()
        and attempt["predecessor"] == predecessor
        and attempt["campaign_id"] == campaign["campaign_id"]
        and attempt["campaign_digest"] == diagnostic_digest(campaign)
        and attempt["manifest_digest"]
        == diagnostic_digest(manifest)
        == diagnostic_digest(registered)
        and attempt["ordinal"] == len(records) + 1
        and attempt["output"] == str(directory / "run"),
        "CAMPAIGN_ACTIVE_BINDING_CHANGED",
    )
    return campaign
