"""Validate compact evidence bindings without opening original evidence artifacts."""

from copy import deepcopy

from .contracts import DiscoveryError, canonical_json, digest, validate_manifest
from .evidence import (
    ASSERTION_FIELDS,
    IDENTITY_FIELDS,
    identity_projection,
    record_identifiers,
    record_identity,
)
from .plan_contract import check, exact, ids, integer, sequence, sha, stamp, string, unique


def evidence_checked(report):
    inventory = report["evidence_inventory"]
    exact(inventory, "external records identity_records crosswalk aliases players")
    external = inventory["external"]
    exact(external, "contract_version review_reference artifacts claims dependency_review")
    artifacts = {}
    for artifact in sequence(external["artifacts"]):
        exact(
            artifact,
            "artifact_id evidence_category provider source_locator retrieved_at_utc "
            "sha256 media_type",
        )
        string(artifact["artifact_id"])
        check(artifact["artifact_id"] not in artifacts)
        artifacts[artifact["artifact_id"]] = artifact
        sha(artifact["sha256"])
        stamp(artifact["retrieved_at_utc"])
    check(type(inventory["identity_records"]) is dict)
    physical_records = {}
    for key, record in inventory["identity_records"].items():
        sha(key)
        exact(record, "artifact_sha256 record_locator record_fingerprint identity_projection")
        sha(record["artifact_sha256"])
        sha(record["record_fingerprint"])
        matches = [a for a in artifacts.values() if a["sha256"] == record["artifact_sha256"]]
        matches = [
            a
            for a in matches
            if (a["media_type"] == "text/csv" and type(record["record_locator"]) is int)
            or (a["media_type"] == "application/json" and type(record["record_locator"]) is str)
        ]
        check(bool(matches))
        check(any(_identity(record, a) == key for a in matches))
        projection = record["identity_projection"]
        exact(projection, "fields record_type identifier_states assertion_states supported")
        check(type(projection["fields"]) is dict and type(projection["supported"]) is bool)
        check(
            set(projection["fields"])
            <= set(IDENTITY_FIELDS + ASSERTION_FIELDS + ("resolves_record_fingerprints",))
        )
        expected = identity_projection(projection["fields"])
        for name in ("record_type", "identifier_states", "assertion_states"):
            check(projection[name] == expected[name])
        # A hidden nonidentity complex field can make original coverage unsupported.
        # Its absence from a compact projection must never upgrade that assertion.
        check(not projection["supported"] or expected["supported"])
        _physical_consistency(
            physical_records,
            (record["artifact_sha256"], matches[0]["media_type"], record["record_locator"]),
            dict(record_fingerprint=record["record_fingerprint"], identity_projection=projection),
            "PHYSICAL_EVIDENCE_CONFLICT",
        )
    check(type(inventory["records"]) is dict)
    for key, entry in inventory["records"].items():
        sha(key)
        exact(entry, "reference record_identity evidence_category provider")
        ref = entry["reference"]
        exact(ref, "artifact_id record_locator selected_fields record_fingerprint")
        check(digest(ref) == key)
        sha(ref["record_fingerprint"])
        check(ref["artifact_id"] in artifacts)
        artifact = artifacts[ref["artifact_id"]]
        check(entry["provider"] == artifact["provider"])
        check(entry["evidence_category"] == artifact["evidence_category"])
        check(entry["record_identity"] in inventory["identity_records"])
        record = inventory["identity_records"][entry["record_identity"]]
        check(record["artifact_sha256"] == artifact["sha256"])
        check(record["record_locator"] == ref["record_locator"])
        check(record["record_fingerprint"] == ref["record_fingerprint"])
        check(_identity(record, artifact) == entry["record_identity"])
        check(_identity(ref, artifact) == entry["record_identity"])
        check(type(ref["selected_fields"]) is dict and bool(ref["selected_fields"]))
        for field, value in ref["selected_fields"].items():
            if field in IDENTITY_FIELDS + ASSERTION_FIELDS + ("resolves_record_fingerprints",):
                projected = record["identity_projection"]["fields"]
                check(
                    field in projected
                    and type(projected[field]) is type(value)
                    and projected[field] == value
                )
    manifest = deepcopy(external)
    # Reuse the accepted manifest validator, restoring full references from digests.
    # Artifact paths were intentionally removed by Discovery V1; no path is opened.
    for artifact in manifest["artifacts"]:
        artifact["relative_path"] = "not-retrieved-offline"
    for claim in sequence(manifest["claims"]):
        exact(
            claim,
            "claim_id claim_type applicable_identifiers evidence_refs "
            "review_reference review_status limitations",
        )
        ids(claim["applicable_identifiers"])
        unique(claim["evidence_refs"], sha)
        check(all(key in inventory["records"] for key in claim["evidence_refs"]))
        claim["evidence_refs"] = [
            inventory["records"][key]["reference"] for key in claim["evidence_refs"]
        ]
    try:
        manifest = validate_manifest(manifest)
    except DiscoveryError as exc:
        from .plan_contract import PlanValidationError

        raise PlanValidationError() from exc
    # Preserve producer ordering/normalization; helpers only need the compact fields.
    index = {}
    for key, record in inventory["identity_records"].items():
        for namespace, values in record_identifiers(record).items():
            for value in values:
                index.setdefault((namespace, value), set()).add(key)
    check(type(inventory["crosswalk"]) is dict)
    physical_crosswalk = {}
    for key, record in inventory["crosswalk"].items():
        sha(key)
        exact(
            record,
            "era raw_depth_chart_id ingestion_run_id source_partition_season "
            "source_record_hash gsis_id espn_id observed_at run_finished_at",
        )
        check(record["era"] in {"weekly", "snapshot"} and digest(record) == key)
        for name in ("raw_depth_chart_id", "ingestion_run_id", "source_partition_season"):
            integer(record[name], 1)
        sha(record["source_record_hash"])
        for name in ("observed_at", "run_finished_at"):
            stamp(record[name])
        for name in ("gsis_id", "espn_id"):
            if record[name] is not None:
                string(record[name])
        if record["espn_id"] is not None:
            ids(dict(gsis=[], espn=[record["espn_id"]]))
        _physical_consistency(
            physical_crosswalk,
            (record["era"], record["raw_depth_chart_id"]),
            record,
            "PHYSICAL_CROSSWALK_CONFLICT",
        )
    return dict(
        manifest=manifest,
        records=inventory["records"],
        identity_records=inventory["identity_records"],
        identifier_index=index,
        coverage=report["coverage"]["external_artifacts"],
        investigation_limits=set(report["coverage"]["external_investigation"]["limits"]),
        investigation_diagnostics=set(report["coverage"]["external_investigation"]["diagnostics"]),
    )


def _physical_consistency(inventory, location, value, code):
    semantic = canonical_json(value)
    check(location not in inventory or inventory[location] == semantic, code)
    inventory[location] = semantic


def _identity(record, artifact):
    locator = record["record_locator"]
    if artifact["media_type"] == "text/csv":
        integer(locator, 1)
    else:
        check(type(locator) is str and (locator == "" or locator.startswith("/")))
        for token in locator.split("/")[1:]:
            check("~" not in token.replace("~0", "").replace("~1", ""))
    return record_identity(
        artifact["sha256"], locator, record["record_fingerprint"], artifact["media_type"]
    )
