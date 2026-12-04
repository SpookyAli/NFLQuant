"""Migration-faithful integrated Discovery V1 inputs for offline planner acceptance."""

from copy import deepcopy

from nfl_quant.core.players.remediation import discover
from nfl_quant.core.players.remediation.contracts import digest

from .conftest import A, B, alias, crosswalk, data, make_manifest, raw, save
from .coverage_fixtures import CoverageEngine
from .test_evidence_semantics import split_fixture


def rehash(report, *, identity=False, dependency=False):
    if identity:
        report["identity_state_fingerprint"] = digest(
            {k: report["evidence_inventory"][k] for k in ("aliases", "players")}
        )
    if dependency:
        report["dependency_fingerprint"] = digest(
            dict(
                dependencies={
                    k: report["coverage"][k]
                    for k in (
                        "verified_relational_dependencies",
                        "reviewed_non_relational_surfaces",
                        "unresolved_dependency_surfaces",
                    )
                },
                raw=report["coverage"]["raw_identifier_surfaces"],
            )
        )
    report["discovery_fingerprint"] = digest(
        {k: v for k, v in report.items() if k not in {"created_at", "discovery_fingerprint"}}
    )
    return report


def integrated_report(tmp_path, scenario="attachment", *, appearances=1, subset=False):
    engine = CoverageEngine()
    rows = [raw(A, index=i + 1) for i in range(appearances)]
    multiple = scenario in {
        "independent",
        "mixed",
        "shared",
        "two_splits",
        "attach_split",
        "mixed_split",
        "shared_splits",
        "same_game",
    }
    if multiple:
        second = raw(B, index=1 if scenario == "same_game" else appearances + 1)
        if scenario == "same_game":
            second["raw_player_stats_id"] += appearances + 1
        rows.append(second)
    engine.inputs = data(rows)
    engine.inputs["players"] = [7]
    engine.inputs["mappings"] = [alias("espn", "123")]
    path, manifest = make_manifest(tmp_path)
    if scenario == "depth":
        engine.inputs["crosswalk"] = [crosswalk()]
    if scenario == "split":
        engine.inputs["mappings"].append(alias("gsis", "legacy", index=2))
        path, manifest = split_fixture(tmp_path)
    elif scenario == "resolved":
        engine.inputs["mappings"].append(alias("gsis", A, index=2))
    elif scenario == "routing":
        engine.inputs["players"], engine.inputs["mappings"] = [], []
        path, manifest = make_manifest(
            tmp_path,
            claim_type="NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND",
            records=[
                dict(
                    gsis_id=A,
                    investigation_complete=True,
                    no_additional_identity_conflict_found=True,
                )
            ],
        )
    elif multiple:
        if scenario not in {"shared", "shared_splits"}:
            engine.inputs["players"].append(8)
        second_owner = 7 if scenario in {"shared", "shared_splits"} else 8
        engine.inputs["mappings"].append(alias("espn", "456", second_owner, 2))
        if scenario in {"two_splits", "attach_split", "mixed_split", "shared_splits"}:
            from .test_evidence_semantics import correction

            if scenario in {"two_splits", "shared_splits"}:
                engine.inputs["mappings"].append(alias("gsis", "legacy", 7, 3))
            engine.inputs["mappings"].append(alias("gsis", "legacy-second", second_owner, 4))
            records = [
                dict(gsis_id=A, espn_id="123"),
                correction(),
                dict(gsis_id=B, espn_id="456"),
                correction(
                    historical_gsis_id="legacy-second",
                    pending_gsis_id=B,
                    corrected_gsis_id=B,
                    espn_id="456",
                ),
            ]
            path, manifest = make_manifest(
                tmp_path, records=records, category="E5", claim_type="ESPN_OWNERSHIP"
            )
            base = manifest["claims"][0]
            claims = []
            for n, (gid, legacy, espn) in enumerate(
                ((A, "legacy", "123"), (B, "legacy-second", "456"))
            ):
                for kind in ("ESPN_OWNERSHIP", "DISTINCT_PERSONS", "CONTRADICTION_RESOLUTION"):
                    index = n * 2 + (kind != "ESPN_OWNERSHIP")
                    claim = deepcopy(base)
                    claim.update(
                        claim_id=f"{n}-{kind}",
                        claim_type=kind,
                        applicable_identifiers=dict(
                            gsis=[gid] if kind == "ESPN_OWNERSHIP" else [gid, legacy], espn=[espn]
                        ),
                    )
                    if scenario == "mixed_split" and n == 0 and kind == "ESPN_OWNERSHIP":
                        claim["review_status"] = "incomplete"
                    claim["evidence_refs"][0].update(
                        record_locator=f"/{index}",
                        selected_fields=records[index],
                        record_fingerprint=digest(records[index]),
                    )
                    claims.append(claim)
            manifest["claims"] = claims
            save(path, manifest)
            return discover(
                engine,
                source_id=1,
                selections=[dict(season=2024, ingestion_run_id=53)],
                candidate_ids=[A, B],
                evidence_manifest=path,
            )
        records = [dict(gsis_id=A, espn_id="123"), dict(gsis_id=B, espn_id="456")]
        path, manifest = make_manifest(tmp_path, records=records)
        claim = deepcopy(manifest["claims"][0])
        claim.update(claim_id="second", applicable_identifiers=dict(gsis=[B], espn=["456"]))
        claim["evidence_refs"][0].update(
            record_locator="/1", selected_fields=records[1], record_fingerprint=digest(records[1])
        )
        manifest["claims"].append(claim)
        if scenario == "mixed":
            manifest["claims"][1]["review_status"] = "incomplete"
        save(path, manifest)
    return discover(
        engine,
        source_id=1,
        selections=[dict(season=2024, ingestion_run_id=53)],
        candidate_ids=[A, B] if multiple and not subset else [A],
        evidence_manifest=path,
    )
