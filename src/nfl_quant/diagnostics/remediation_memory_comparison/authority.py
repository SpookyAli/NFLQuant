"""Reviewed content references, public authorization receipts and exclusive output custody."""

import json
import re
from pathlib import Path

from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum, diagnostic_digest

from .contracts import CANDIDATE_SHA, ORIGINAL_SHA, exact, require
from .contracts import load_json as read_json

AUTHORIZATION = "remediation_memory_comparison_authorization_v1"
REVIEW = "remediation_memory_comparison_review_v1"
INTEGRATION = "remediation_memory_comparison_integration_acceptance_v1"


def identifier(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) is not None,
        "IDENTITY_INVALID",
    )
    return value


def digest(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None,
        "DIGEST_INVALID",
    )
    return value


def reference(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/#-]{0,199}", value) is not None,
        "REVIEW_REFERENCE_INVALID",
    )
    return value


def diagnostic_identity(manifest):
    binding = manifest["arms"]["candidate"]
    return dict(
        commit=binding["diagnostic_commit"],
        tree=binding["diagnostic_tree"],
        content_digest=diagnostic_digest(
            [(e["path"], e["git_blob"]) for e in binding["diagnostics"]]
        ),
    )


def output_path(path, manifest):
    path = Path(path).resolve()
    for key in ("historical_root", "acceptance_root"):
        require(
            not path.is_relative_to(Path(manifest["archives"][key]).resolve()),
            "OUTPUT_INSIDE_ARCHIVE",
        )
    for root in [
        Path(manifest["settings_root"]),
        *(Path(a["root"]) for a in manifest["arms"].values()),
    ]:
        if path.is_relative_to(root):
            require(
                path != root and path.is_relative_to(root / "tmp"), "OUTPUT_INSIDE_SOURCE_OR_CONFIG"
            )
    require(
        not any(
            p.lower() in (".git", ".aws", ".codex", ".agents") or p.lower().startswith(".env")
            for p in path.parts
        ),
        "OUTPUT_INSIDE_SOURCE_OR_CONFIG",
    )
    return path


def exclusive_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
        )
        stream.flush()
        import os

        os.fsync(stream.fileno())


def integration(record, manifest):
    exact(record, ("contract", "path", "sha256", "review_reference", "diagnostic_identity"))
    require(record["contract"] == INTEGRATION, "INTEGRATION_IDENTITY_REQUIRED")
    digest(record["sha256"])
    reference(record["review_reference"])
    require(
        record["diagnostic_identity"] == diagnostic_identity(manifest),
        "INTEGRATION_IMPLEMENTATION_CHANGED",
    )
    path = Path(record["path"]).resolve(strict=True)
    require(
        not path.is_symlink() and checksum(path) == record["sha256"], "INTEGRATION_EVIDENCE_CHANGED"
    )
    evidence = read_json(path)
    exact(
        evidence,
        (
            "contract",
            "purpose",
            "status",
            "review_reference",
            "diagnostic_identity",
            "original_sha256",
            "candidate_sha256",
            "database_verification",
        ),
    )
    require(
        evidence["contract"] == INTEGRATION
        and evidence["purpose"] == "disposable_postgresql_integration"
        and evidence["status"] == "ACCEPTED"
        and evidence["review_reference"] == record["review_reference"]
        and evidence["diagnostic_identity"] == record["diagnostic_identity"]
        and evidence["original_sha256"] == ORIGINAL_SHA
        and evidence["candidate_sha256"] == CANDIDATE_SHA,
        "INTEGRATION_ACCEPTANCE_REQUIRED",
    )
    database = evidence["database_verification"]
    exact(
        database,
        (
            "sanitized_identity_sha256",
            "server_version",
            "protections_verified",
            "effective_protections",
        ),
    )
    digest(database["sanitized_identity_sha256"])
    reference(database["server_version"])
    require(database["protections_verified"] is True, "INTEGRATION_PROTECTIONS_UNVERIFIED")
    require(
        diagnostic_digest(database["effective_protections"])
        == diagnostic_digest(
            dict(
                dialect="postgresql",
                driver="psycopg",
                isolation="repeatable read",
                readonly="on",
                statement_timeout_ms=15000,
                lock_timeout_ms=2000,
            )
        ),
        "INTEGRATION_PROTECTIONS_UNVERIFIED",
    )
    return {k: record[k] for k in ("contract", "sha256", "review_reference", "diagnostic_identity")}


def reviewed(manifest, campaign_id, record):
    exact(
        record,
        (
            "contract",
            "review_reference",
            "manifest_digest",
            "campaign_id",
            "diagnostic_identity",
            "integration_evidence",
        ),
    )
    require(manifest["purpose"] == "live" and record["contract"] == REVIEW, "LIVE_REVIEW_REQUIRED")
    reference(record["review_reference"])
    require(
        record["manifest_digest"] == diagnostic_digest(manifest)
        and record["campaign_id"] == campaign_id
        and record["diagnostic_identity"] == diagnostic_identity(manifest)
        and record["diagnostic_identity"]["commit"] is not None,
        "REVIEWED_MANIFEST_IDENTITY_REQUIRED",
    )
    return dict(
        review_reference=record["review_reference"],
        review_digest=diagnostic_digest(record),
        manifest_digest=record["manifest_digest"],
        diagnostic_identity=record["diagnostic_identity"],
        integration_evidence=integration(record["integration_evidence"], manifest),
    )


def authorization(manifest, config, campaign, attempt_id, arm, index):
    if manifest["purpose"] == "synthetic":
        require(config is None and campaign["review"] is None, "SYNTHETIC_AUTHORIZATION_INVALID")
        return dict(
            contract=AUTHORIZATION,
            purpose="synthetic",
            authorization_digest=None,
            authorization_content=None,
            review_reference=None,
            manifest_digest=diagnostic_digest(manifest),
            campaign_id=campaign["campaign_id"],
            attempt_id=attempt_id,
            arm=arm,
            ordinal=index,
            diagnostic_identity=diagnostic_identity(manifest),
            integration_evidence=None,
        )
    exact(
        config,
        (
            "contract",
            "review",
            "campaign_id",
            "attempt_id",
            "arm",
            "ordinal",
            "allow_postgresql",
            "allow_single_arm",
            "mem02c_integration_accepted",
        ),
    )
    require(
        config["contract"] == AUTHORIZATION
        and config["campaign_id"] == campaign["campaign_id"]
        and config["attempt_id"] == attempt_id
        and config["arm"] == arm
        and type(config["ordinal"]) is int
        and config["ordinal"] == index
        and all(
            config[k] is True
            for k in ("allow_postgresql", "allow_single_arm", "mem02c_integration_accepted")
        ),
        "LIVE_AUTHORIZATION_INCOMPLETE",
    )
    accepted = reviewed(manifest, campaign["campaign_id"], config["review"])
    require(accepted == campaign["review"], "CAMPAIGN_REVIEW_CHANGED")
    return dict(
        contract=AUTHORIZATION,
        purpose="live",
        authorization_digest=diagnostic_digest(config),
        authorization_content=config,
        review_reference=accepted["review_reference"],
        manifest_digest=diagnostic_digest(manifest),
        campaign_id=campaign["campaign_id"],
        attempt_id=attempt_id,
        arm=arm,
        ordinal=index,
        diagnostic_identity=accepted["diagnostic_identity"],
        integration_evidence=accepted["integration_evidence"],
    )
