"""Offline PBP reference provenance and counts remain independently checkable."""

import pytest

from nfl_quant.core.players.remediation.contracts import digest, ordered
from nfl_quant.core.players.remediation.discovery_validation import validate_discovery
from nfl_quant.core.players.remediation.plan_contract import PlanValidationError

from .planner_fixtures import integrated_report, rehash


@pytest.mark.parametrize(
    "change",
    [
        "matching_fingerprint",
        "reference_eligibility",
        "duplicate_field",
        "global_counts",
        "matching_counts",
        "eligible_rows",
        "field_states",
        "registry",
        "type",
        "unknown_key",
    ],
)
def test_rehashed_invalid_pbp_accounting_is_rejected(tmp_path, change):
    report = integrated_report(tmp_path)
    pbp = next(s for s in report["coverage"]["raw_identifier_surfaces"] if "contract_version" in s)
    if change == "matching_fingerprint":
        pbp["matching_evidence_fingerprint"] = "f" * 64
    elif change == "reference_eligibility":
        pbp["source_references"][0]["run_eligible"] = False
        pbp["matching_evidence_fingerprint"] = digest(ordered(pbp["source_references"]))
    elif change == "duplicate_field":
        pbp["source_references"].append(dict(pbp["source_references"][0]))
        pbp["matching_evidence_fingerprint"] = digest(ordered(pbp["source_references"]))
    elif change == "global_counts":
        pbp["counts"]["raw_versions_inspected"] += 1
    elif change == "matching_counts":
        pbp["counts"]["matching_eligible_raw_versions"] += 1
    elif change == "eligible_rows":
        pbp["eligible_evidence_rows"] = 0
    elif change == "field_states":
        pbp["field_states"]["passer_player_id"]["STANDARD_GSIS"] = 99
    elif change == "registry":
        pbp["derived_fields"] = []
    elif change == "type":
        pbp["counts"]["matching_raw_versions"] = True
    else:
        pbp["top_level_keys"].append("unknown_player_id")
    rehash(report, dependency=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)


def test_matching_pbp_reference_must_belong_to_recorded_identity_scope(tmp_path):
    report = integrated_report(tmp_path)
    pbp = next(s for s in report["coverage"]["raw_identifier_surfaces"] if "contract_version" in s)
    pbp["source_references"][0]["identifier_value"] = "00-9999999"
    pbp["matching_evidence_fingerprint"] = digest(ordered(pbp["source_references"]))
    rehash(report, dependency=True)
    with pytest.raises(PlanValidationError):
        validate_discovery(report)
