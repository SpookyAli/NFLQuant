"""Explicit offline operations and one future individually authorized measurement."""

import argparse
import time
from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

from nfl_quant.diagnostics.remediation_profiling.artifacts import (
    diagnostic_digest,
    write_json,
)
from nfl_quant.diagnostics.remediation_profiling.lifecycle import SingleFlight
from nfl_quant.diagnostics.remediation_profiling.resources import Limits
from nfl_quant.diagnostics.remediation_profiling.safety import no_database

from .authority import output_path
from .bindings import make_manifest, validate
from .contracts import CONTRACT, ContractError, ordinal, require
from .contracts import load_json as read_json
from .receipts import compare, seal, verify
from .supervisor import spawn


def run(
    manifest_path,
    arm,
    index,
    output,
    settings_root,
    *,
    expected_purpose,
    approval=None,
    campaign_root=None,
    attempt_id=None,
):
    from . import campaign
    from .authority import output_path
    from .bindings import import_origins
    from .environment import attempt_observation, clock

    started = time.perf_counter()
    manifest_path = Path(manifest_path).resolve(strict=True)
    manifest = read_json(manifest_path)
    with no_database():
        binding = validate(manifest)
        parent_initial = import_origins(manifest, "candidate")
    require(manifest["purpose"] == expected_purpose, "MODE_PURPOSE_MISMATCH")
    ordinal(arm, index)
    require(campaign_root is not None, "REGISTERED_CAMPAIGN_REQUIRED")
    require(
        str(Path(settings_root).resolve(strict=True)) == manifest["settings_root"],
        "SETTINGS_ROOT_CHANGED",
    )
    with campaign.ownership(campaign_root):
        attempt = campaign.reserve(
            campaign_root, manifest, arm, index, attempt_id=attempt_id, config=approval
        )
        receipt = None
        try:
            reserved = Path(attempt["output"])
            require(
                output is None or output_path(output, manifest) == reserved,
                "CAMPAIGN_OUTPUT_CHANGED",
            )
            reserved.mkdir(exist_ok=False)
            write_json(reserved / "manifest.json", manifest)
            write_json(reserved / "attempt.json", attempt)
            write_json(reserved / "authorization.json", attempt["authorization"])
            expected_binding = dict(
                manifest_digest=binding,
                arm=arm,
                ordinal=index,
                run_id=attempt["run_id"],
                campaign_digest=attempt["campaign_digest"],
                attempt_digest=diagnostic_digest(attempt),
            )
            write_json(
                reserved / "preflight.json",
                dict(expected_binding, purpose=manifest["purpose"], mode=manifest["mode"]),
            )
            lease = summary = None
            parent_status = reason = None
            initial_environment = attempt_observation()
            try:
                with no_database() if expected_purpose == "synthetic" else nullcontext():
                    campaign.active(campaign_root, attempt, manifest)
                    if expected_purpose == "live":
                        lease = SingleFlight(Path(settings_root), uuid4().hex)
                    job = dict(
                        purpose=manifest["purpose"],
                        mode=manifest["mode"],
                        arm=arm,
                        ordinal=index,
                        repo=manifest["arms"][arm]["root"],
                        settings_root=manifest["settings_root"],
                        manifest_path=str(reserved / "manifest.json"),
                        authorization=approval,
                        campaign_root=str(Path(campaign_root).resolve()),
                        attempt=attempt,
                        input_binding=expected_binding,
                    )
                    summary = spawn(
                        job,
                        reserved / "worker",
                        Limits(**manifest["limits"]),
                        lease=lease,
                        started=started,
                    )
                    final = validate(manifest)
                    require(final == binding, "PARENT_CUSTODY_CHANGED")
                    write_json(reserved / "custody_final.json", dict(manifest_digest=final))
            except ContractError:
                parent_status, reason = "CUSTODY_FAILURE", "PARENT_BINDING_FAILED"
            except BaseException:
                parent_status, reason = "RESOURCE_LIFECYCLE_FAILURE", "PARENT_OR_WORKER_FAILED"
            finally:
                if lease is not None:
                    try:
                        lease.close(
                            verified_cleanup=summary is not None
                            and summary["worker_termination_verified"]
                            and summary["process_tree_termination_verified"]
                        )
                    except BaseException:
                        if parent_status is None:
                            parent_status, reason = (
                                "RESOURCE_LIFECYCLE_FAILURE",
                                "LEASE_RELEASE_UNVERIFIED",
                            )
            with no_database():
                parent_final = import_origins(manifest, "candidate")
                write_json(
                    reserved / "parent_custody.json",
                    dict(
                        initial=parent_initial,
                        final=parent_final,
                        diagnostic_identity=attempt["authorization"]["diagnostic_identity"],
                    ),
                )
                write_json(
                    reserved / "attempt_environment.json",
                    dict(
                        initial=initial_environment,
                        end=clock(),
                        environment_digest=diagnostic_digest(manifest["environment"]),
                        settings_root=manifest["settings_root"],
                    ),
                )
                write_json(
                    reserved / "parent_outcome.json", dict(status=parent_status, reason=reason)
                )
                receipt = seal(reserved, started=started)
            return receipt
        finally:
            campaign.finish(campaign_root, attempt, receipt)


def parser():
    result = argparse.ArgumentParser(
        description="Explicit versioned offline comparison; no default live mode"
    )
    sub = result.add_subparsers(dest="operation", required=True)
    for name in ("preflight", "synthetic", "measure", "create-campaign"):
        p = sub.add_parser(name)
        p.add_argument("--manifest", type=Path, required=True)
        if name not in ("preflight", "create-campaign"):
            p.add_argument("--arm", choices=("original", "candidate"), required=True)
            p.add_argument("--ordinal", type=int, required=True)
            p.add_argument("--output", type=Path)
            p.add_argument("--campaign", type=Path, required=True)
            p.add_argument("--attempt-id")
            p.add_argument("--settings-root", type=Path, required=True)
        if name == "create-campaign":
            p.add_argument("--output", type=Path, required=True)
            p.add_argument("--campaign-id")
            p.add_argument("--review", type=Path)
        if name == "measure":
            p.add_argument("--authorization", type=Path, required=True)
    p = sub.add_parser("verify")
    p.add_argument("--run", type=Path, required=True)
    p = sub.add_parser("compare")
    p.add_argument("--campaign", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("freeze")
    for name in (
        "original-root",
        "candidate-root",
        "historical-root",
        "acceptance-root",
        "settings-root",
        "output",
    ):
        p.add_argument("--" + name, type=Path, required=True)
    for name in ("original-production-commit", "candidate-production-commit", "diagnostic-commit"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--mode", choices=("minimal", "detailed"), required=True)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.operation in ("synthetic", "measure"):
            result = run(
                args.manifest,
                args.arm,
                args.ordinal,
                args.output,
                args.settings_root,
                expected_purpose="live" if args.operation == "measure" else "synthetic",
                approval=read_json(args.authorization) if args.operation == "measure" else None,
                campaign_root=args.campaign,
                attempt_id=args.attempt_id,
            )
        else:
            with no_database():
                if args.operation == "preflight":
                    result = dict(
                        contract=CONTRACT,
                        status="PREFLIGHT_VERIFIED",
                        manifest_digest=validate(read_json(args.manifest)),
                        automatic_progression=False,
                    )
                elif args.operation == "create-campaign":
                    from .campaign import create

                    result = create(
                        args.manifest,
                        args.output,
                        campaign_id=args.campaign_id,
                        review=read_json(args.review) if args.review else None,
                    )
                    result = dict(status="CAMPAIGN_REGISTERED", campaign_id=result["campaign_id"])
                elif args.operation == "verify":
                    result = verify(args.run)
                elif args.operation == "compare":
                    result = compare(args.campaign)
                    manifest = read_json(args.campaign / "manifest.json")
                    write_json(output_path(args.output, manifest), result)
                else:
                    result = make_manifest(
                        args.original_root,
                        args.candidate_root,
                        args.historical_root,
                        args.acceptance_root,
                        purpose="live",
                        mode=args.mode,
                        settings_root=args.settings_root,
                        commits=dict(
                            original=args.original_production_commit,
                            candidate=args.candidate_production_commit,
                            diagnostic=args.diagnostic_commit,
                        ),
                    )
                    write_json(output_path(args.output, result), result)
                    result = dict(
                        status="FROZEN_MANIFEST_WRITTEN", manifest_digest=diagnostic_digest(result)
                    )
        print(result.get("status", "VERIFIED"))
        return (
            0
            if result.get("complete")
            or result.get("status")
            in (
                "PREFLIGHT_VERIFIED",
                "FROZEN_MANIFEST_WRITTEN",
                "CAMPAIGN_REGISTERED",
                "ACCEPTED",
                "SYNTHETIC_ONLY",
            )
            else 2
        )
    except ContractError, OSError, ValueError, KeyError, TypeError:
        print("COMPARISON_REJECTED_OR_INCOMPLETE; preserve outputs; no automatic retry")
        return 1
