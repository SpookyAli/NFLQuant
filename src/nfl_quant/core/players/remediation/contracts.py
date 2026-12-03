"""Strict local evidence contracts and deterministic semantic primitives."""

import json
import re
from datetime import UTC, datetime

from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
    canonical_json,
    normalize_json_value,
)

MANIFEST = "player_identity_remediation_evidence_manifest_v1"
DISCOVERY = "player_identity_remediation_discovery_v1"
RESOLVER = "player_identity_remediation_resolver_v1"
CLAIMS = {
    "GSIS_ESPN_PAIR",
    "DISTINCT_PERSONS",
    "ESPN_OWNERSHIP",
    "CONTRADICTION_RESOLUTION",
    "NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
}
SURFACES = {
    "repository_consumers",
    "publication_manifests",
    "model_artifacts",
    "prediction_artifacts",
    "serialized_references",
    "identifier_caches",
    "external_consumers",
}
DIAGNOSTICS = frozenset(
    """SOURCE_INTEGRITY_FAILURE INVALID_IDENTIFIER EVIDENCE_MISSING
EVIDENCE_HASH_MISMATCH EVIDENCE_RECORD_NOT_FOUND EVIDENCE_PROJECTION_MISMATCH
EVIDENCE_CLAIM_UNSUPPORTED EVIDENCE_CONTRADICTION IDENTITY_LINK_UNCONFIRMED
ESPN_OWNERSHIP_UNCONFIRMED HISTORICAL_IDENTITY_UNVERIFIED PENDING_GSIS_ALREADY_ASSIGNED
EXISTING_OWNER_MISMATCH CANONICAL_ALIAS_CONFLICT FUNCTIONAL_DEPENDENCY_EXISTS
ALIAS_DEPENDENCY_EXISTS DEPENDENCY_SCOPE_UNKNOWN UNSUPPORTED_DEPENDENCY_STRUCTURE
CROSSWALK_SCOPE_INCOMPLETE EVIDENCE_SCOPE_INCOMPLETE UNSUPPORTED_REMEDIATION""".split()
)


class DiscoveryError(ValueError):
    """Safe machine-readable error, without file contents or database credentials."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(condition, code="EVIDENCE_CLAIM_UNSUPPORTED"):
    if not condition:
        raise DiscoveryError(code)


def fields(value, names):
    require(isinstance(value, dict) and set(value) == set(names.split()))


def nonblank(value):
    require(isinstance(value, str) and bool(value.strip()))
    return value


def sha(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None)
    return value


def utc(value):
    try:
        stamp = datetime.fromisoformat(value)
        require(stamp.tzinfo is not None and stamp.utcoffset() is not None)
        return stamp.astimezone(UTC).isoformat()
    except (ValueError, TypeError) as exc:
        raise DiscoveryError("EVIDENCE_CLAIM_UNSUPPORTED") from exc


def strict_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result)
            result[key] = value
        return result

    def invalid(value):
        raise DiscoveryError("EVIDENCE_CLAIM_UNSUPPORTED")

    try:
        value = json.loads(data, object_pairs_hook=unique, parse_constant=invalid)
        canonical_json({"value": value})  # Reject overflowed JSON float literals as well.
        return value
    except (ValueError, UnicodeError, TypeError) as exc:
        raise DiscoveryError("EVIDENCE_CLAIM_UNSUPPORTED") from exc


def ordered(rows):
    return sorted(normalize_json_value(rows), key=lambda r: canonical_json({"row": r}))


def digest(value):
    return build_source_record_hash({"value": value})


def identifiers(value):
    fields(value, "gsis espn")
    for namespace, values in value.items():
        require(isinstance(values, list) and len(values) == len(set(map(str, values))))
        for item in values:
            nonblank(item)
            if namespace == "espn":
                require(re.fullmatch("[0-9]+", item) is not None and int(item) > 0)
    return {k: sorted(v) for k, v in value.items()}


def validate_manifest(value):
    fields(value, "contract_version review_reference artifacts claims dependency_review")
    require(value["contract_version"] == MANIFEST)
    nonblank(value["review_reference"])
    require(isinstance(value["artifacts"], list) and isinstance(value["claims"], list))
    artifacts, claims = [], []
    for artifact in value["artifacts"]:
        fields(
            artifact,
            "artifact_id evidence_category provider source_locator retrieved_at_utc "
            "relative_path sha256 media_type",
        )
        item = dict(artifact)
        for name in ("artifact_id", "provider", "source_locator", "relative_path"):
            nonblank(item[name])
        require(item["evidence_category"] in {"E3", "E4", "E5", "E6"})
        require(item["media_type"] in {"text/csv", "application/json"})
        sha(item["sha256"])
        item["retrieved_at_utc"] = utc(item["retrieved_at_utc"])
        artifacts.append(item)
    require(len({a["artifact_id"] for a in artifacts}) == len(artifacts))
    for claim in value["claims"]:
        fields(
            claim,
            "claim_id claim_type applicable_identifiers evidence_refs review_reference "
            "review_status limitations",
        )
        nonblank(claim["claim_id"])
        nonblank(claim["review_reference"])
        require(claim["claim_type"] in CLAIMS)
        require(claim["review_status"] in {"reviewed", "incomplete", "rejected"})
        require(isinstance(claim["limitations"], list))
        for limitation in claim["limitations"]:
            nonblank(limitation)
        require(isinstance(claim["evidence_refs"], list) and bool(claim["evidence_refs"]))
        refs = []
        for ref in claim["evidence_refs"]:
            fields(ref, "artifact_id record_locator selected_fields record_fingerprint")
            require(ref["artifact_id"] in {a["artifact_id"] for a in artifacts})
            require(isinstance(ref["selected_fields"], dict) and bool(ref["selected_fields"]))
            sha(ref["record_fingerprint"])
            refs.append(ref)
        claims.append(
            dict(
                claim,
                applicable_identifiers=identifiers(claim["applicable_identifiers"]),
                evidence_refs=ordered(refs),
                limitations=sorted(claim["limitations"]),
            )
        )
    require(len({c["claim_id"] for c in claims}) == len(claims))
    review = value["dependency_review"]
    require(isinstance(review, list))
    for item in review:
        fields(item, "surface scope review_reference status limitations")
        for name in ("surface", "scope", "review_reference"):
            nonblank(item[name])
        require(item["status"] in {"reviewed", "not_applicable", "unresolved"})
        require(isinstance(item["limitations"], list))
        for limitation in item["limitations"]:
            nonblank(limitation)
    require(len({r["surface"] for r in review}) == len(review))
    return dict(
        value,
        artifacts=ordered(artifacts),
        claims=ordered(claims),
        dependency_review=ordered(review),
    )
