"""Pure kickoff-order research construction; no historical availability is inferred."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from copy import deepcopy
from datetime import UTC, datetime

from nfl_quant.features.player_game_usage.calculator import calculate_player_game_usage
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.player_stats_contract import integer
from nfl_quant.research.player_observations import definitions as parent
from nfl_quant.research.receiving_yards_dataset.definitions import (
    ANALYTICAL_FIELDS,
    AVERAGE_METRICS,
    EVALUATION_CLASS,
    EVIDENCE_ID_FIELDS,
    LABEL_FIELD,
    MATURITY_EXCLUDED_FIELDS,
    MATURITY_EXCLUSION_REASONS,
    MATURITY_FIELDS,
    MODEL_INPUT_FIELDS,
    OBSERVATION_REFERENCE_FIELDS,
    PARTITIONS,
    RATIO_METRICS,
    ROW_FIELDS,
    SPLIT_FIELDS,
    VERSION,
    WINDOW_SIZES,
)


def _record(value, fields):
    if not isinstance(value, Mapping) or set(value) != set(fields):
        raise ValueError(f"Expected exact fields: {fields}")


def _list(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")
    return value


def _hash(value):
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Expected lowercase SHA-256 fingerprint")
    return value


def _number(value, name, minimum=0, maximum=2**63 - 1):
    return integer(value, name, minimum, maximum)


def _utc(value, name):
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        return value.astimezone(UTC)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{name} must be a timezone-aware datetime representable in UTC") from exc


def _scope(row):
    if (
        row["research_contract_version"] != parent.VERSION
        or row["evaluation_class"] != EVALUATION_CLASS
    ):
        raise ValueError("Expected DR-08 RETROSPECTIVE_RESEARCH scope")


def _source_key(row):
    return row["source_id"], row["source_partition_season"]


def _order(row):
    return row["kickoff_at"], row["game_id"], row["player_id"]


def _observation(row, accepted, report):
    _record(row, parent.ACCEPTED_FIELDS if accepted else parent.EXCLUDED_FIELDS)
    _scope(row)
    value = dict(row)
    for name in (
        "source_id",
        "raw_player_stats_id",
        "selected_ingestion_run_id",
        "raw_ingestion_run_id",
    ):
        value[name] = _number(row[name], name, 1)
    for name in ("season", "source_partition_season"):
        value[name] = _number(row[name], name, 1920, 32767)
    value["week"] = _number(row["week"], "week", 1, 32767)
    if value["season"] != value["source_partition_season"]:
        raise ValueError("Observation season/partition contradiction")
    for name in ("source_game_id", "source_team", "source_season_type", "mapping_snapshot_id"):
        _text(row[name], name)
    if row["source_player_id"] is not None:
        _text(row["source_player_id"], "source_player_id")
    _hash(row["source_record_hash"])
    if _hash(row["mapping_inputs_fingerprint"]) != report["mapping_inputs_fingerprint"]:
        raise ValueError("Observation mapping fingerprint contradicts report")
    if row["mapping_snapshot_id"] != report["mapping_provenance"]["mapping_snapshot_id"]:
        raise ValueError("Observation mapping provenance contradicts report")
    if row["hash_validation"] not in parent.HASH_VALIDATION_MODES:
        raise ValueError("Invalid payload/hash verification mode")
    for name in ("source_first_observed_at", "source_observed_at"):
        value[name] = _utc(row[name], name)
    if value["source_observed_at"] < value["source_first_observed_at"]:
        raise ValueError("Source observation precedes first observation")
    value["raw_ingested_at"] = (
        _utc(row["raw_ingested_at"], "raw_ingested_at")
        if row["raw_ingested_at"] is not None
        else None
    )
    for name in parent.STAT_FIELDS:
        value[name] = _number(row[name], name, -(2**31) if name.endswith("yards") else 0, 2**31 - 1)
    if accepted:
        for name in ("game_id", "player_id", "team_id"):
            value[name] = _number(row[name], name, 1)
        value["kickoff_at"] = _utc(row["kickoff_at"], "kickoff_at")
        if (
            row["season_phase"] != "regular"
            or row["source_season_type"] != "REG"
            or row["source_player_id"] is None
        ):
            raise ValueError("Accepted observation is not an identified regular-season row")
        for name in EVIDENCE_ID_FIELDS:
            refs = _list(row[name], name)
            if not refs or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
                raise ValueError("Mapping evidence IDs must be nonempty nonblank text lists")
            if refs != sorted(set(refs)):
                raise ValueError("Mapping evidence IDs must be sorted and unique")
            value[name] = list(refs)
    else:
        if row["exclusion_reason"] not in parent.EXCLUSION_REASONS:
            raise ValueError("Invalid DR-08 exclusion reason")
        if (row["source_player_id"] is None) != (row["exclusion_reason"] == "ANONYMOUS_PLAYER"):
            raise ValueError("Anonymous observation/exclusion contradiction")
    return value


def _parent_report(report):
    _record(report, parent.REPORT_FIELDS)
    _scope(report)
    fingerprint = _hash(report["research_fingerprint"])
    try:
        actual = build_source_record_hash(
            {k: v for k, v in report.items() if k != "research_fingerprint"}
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Malformed DR-08 fingerprint content") from exc
    if actual != fingerprint:
        raise ValueError("DR-08 research fingerprint mismatch")
    if report["snapshot_reconciled"] is not True:
        raise ValueError("DR-08 snapshot must be reconciled")
    if (
        report["upstream_coverage"] != "NOT_CERTIFIED"
        or report["identity_verification"] != "CALLER_ASSERTED"
    ):
        raise ValueError("Unsupported DR-08 certification assertions")
    _hash(report["mapping_inputs_fingerprint"])
    _record(report["mapping_provenance"], parent.PROVENANCE_FIELDS)
    for name, value in report["mapping_provenance"].items():
        _text(value, name)
    _hash(report["mapping_provenance"]["evidence_sha256"])
    accepted = [
        _observation(row, True, report)
        for row in _list(report["accepted_observations"], "accepted observations")
    ]
    excluded = [
        _observation(row, False, report)
        for row in _list(report["excluded_observations"], "excluded observations")
    ]
    all_rows = accepted + excluded
    keys, raw_ids, semantic, source_grain, game_metadata = set(), set(), set(), set(), {}
    snapshots, run_sources = {}, {}
    for snapshot in _list(report["snapshots"], "snapshots"):
        _record(
            snapshot,
            (
                *parent.SNAPSHOT_FIELDS,
                "supplied_rows",
                "accepted_observations",
                "excluded_observations",
            ),
        )
        source = _number(snapshot["source_id"], "source_id", 1)
        season = _number(snapshot["source_partition_season"], "partition season", 1920, 32767)
        run = _number(snapshot["ingestion_run_id"], "ingestion_run_id", 1)
        key = source, season
        if key in snapshots or (run in run_sources and run_sources[run] != source):
            raise ValueError("Duplicate snapshot or contradictory run source")
        if snapshot["dataset_name"] != "player_stats_weekly" or snapshot["status"] != "succeeded":
            raise ValueError("Invalid selected snapshot assertion")
        _number(snapshot["source_row_count"], "source_row_count", 1)
        for name in ("supplied_rows", "accepted_observations", "excluded_observations"):
            _number(snapshot[name], name)
        snapshots[key], run_sources[run] = snapshot, source
    for row in all_rows:
        scope = _source_key(row)
        if (
            scope not in snapshots
            or row["selected_ingestion_run_id"] != snapshots[scope]["ingestion_run_id"]
        ):
            raise ValueError("Observation does not belong to selected snapshot")
        raw_id, hash_key = row["raw_player_stats_id"], (*scope, row["source_record_hash"])
        grain = (*scope, row["source_game_id"], row["source_player_id"])
        if raw_id in raw_ids or hash_key in semantic or grain in source_grain:
            raise ValueError("Duplicate RAW identity, semantic version or source player-game")
        raw_ids.add(raw_id)
        semantic.add(hash_key)
        source_grain.add(grain)
        run, source = row["raw_ingestion_run_id"], row["source_id"]
        if run in run_sources and run_sources[run] != source:
            raise ValueError("Contradictory original run source")
        run_sources[run] = source
    for row in accepted:
        key = row["game_id"], row["player_id"]
        if key in keys:
            raise ValueError("Duplicate canonical player-game observation")
        keys.add(key)
        metadata = row["season"], row["season_phase"], row["week"], row["kickoff_at"]
        if row["game_id"] in game_metadata and game_metadata[row["game_id"]] != metadata:
            raise ValueError("Inconsistent canonical game metadata")
        game_metadata[row["game_id"]] = metadata
    for key, snapshot in snapshots.items():
        a = sum(_source_key(row) == key for row in accepted)
        e = sum(_source_key(row) == key for row in excluded)
        expected = (a + e, a + e, a, e)
        observed = tuple(
            snapshot[name]
            for name in (
                "source_row_count",
                "supplied_rows",
                "accepted_observations",
                "excluded_observations",
            )
        )
        if observed != expected:
            raise ValueError("Snapshot population counts contradict observations")
    reasons = Counter(row["exclusion_reason"] for row in excluded)
    modes = Counter(row["hash_validation"] for row in all_rows)
    expected_counts = dict(
        selected_snapshots=len(snapshots),
        input_observations=len(all_rows),
        membership_rows=len(all_rows),
        accepted_observations=len(accepted),
        excluded_observations=len(excluded),
        exclusions_by_reason={reason: reasons[reason] for reason in parent.EXCLUSION_REASONS},
        hash_validation_counts={mode: modes[mode] for mode in parent.HASH_VALIDATION_MODES},
    )
    _record(report["counts"], expected_counts)
    for name, expected in expected_counts.items():
        value = report["counts"][name]
        if isinstance(expected, dict):
            _record(value, expected)
            for key, count in value.items():
                _number(count, key)
        else:
            _number(value, name)
        if value != expected:
            raise ValueError(f"DR-08 reported count contradiction: {name}")
    return sorted(accepted, key=_order), fingerprint, len(excluded)


def _maturity(evidence, rows, fingerprint):
    if isinstance(evidence, (str, bytes, Mapping)) or not isinstance(evidence, Iterable):
        raise ValueError("maturity_evidence must be an iterable of mappings")
    games = {row["game_id"] for row in rows}
    result = {}
    for item in evidence:
        _record(item, MATURITY_FIELDS)
        game = _number(item["game_id"], "game_id", 1)
        if game not in games or _hash(item["parent_research_fingerprint"]) != fingerprint:
            raise ValueError("Maturity evidence references the wrong research scope")
        if game in result:
            raise ValueError("Duplicate or contradictory maturity evidence")
        if type(item["is_final"]) is not bool or type(item["statistics_final"]) is not bool:
            raise ValueError("Maturity assertions must be genuine booleans")
        _text(item["evidence_reference"], "evidence_reference")
        result[game] = dict(item, game_id=game)
    return result


def _reference(row, evidence):
    value = {
        **row,
        "maturity_evidence_reference": evidence["evidence_reference"] if evidence else None,
    }
    return {name: deepcopy(value[name]) for name in OBSERVATION_REFERENCE_FIELDS}


def _aggregate(rows):
    # Public PA-02 mathematical definitions; the strict PA-02 selector is not invoked.
    totals = {name: sum(row[name] for row in rows) for name in AVERAGE_METRICS}
    averages = {
        f"avg_{name}": total / len(rows) if rows else None for name, total in totals.items()
    }
    ratios = {
        name: totals[numerator] / totals[denominator] if totals[denominator] else None
        for name, (numerator, denominator) in RATIO_METRICS.items()
    }
    return {**averages, **ratios}


def build_retrospective_receiving_yards_dataset(
    *, research_report, maturity_evidence, split_configuration
):
    """Build fresh retrospective rows from validated DR-08 and caller maturity assertions.

    History uses same-season, strictly earlier kickoffs, including earlier held-out
    games under sequential evaluation. No actual completion/availability is inferred.
    """
    accepted, fingerprint, excluded_dr08 = _parent_report(research_report)
    _record(split_configuration, SPLIT_FIELDS)
    splits = {name: _utc(split_configuration[name], name) for name in SPLIT_FIELDS}
    if splits["training_end_at"] >= splits["validation_end_at"]:
        raise ValueError("training_end_at must precede validation_end_at")
    evidence = _maturity(maturity_evidence, accepted, fingerprint)
    eligible, exclusions = [], []
    for row in accepted:
        assertion = evidence.get(row["game_id"])
        reason = (
            "MISSING_MATURITY_EVIDENCE"
            if assertion is None
            else "GAME_NOT_FINAL"
            if not assertion["is_final"]
            else "STATISTICS_NOT_FINAL"
            if not assertion["statistics_final"]
            else None
        )
        if reason:
            value = {**_reference(row, assertion), "exclusion_reason": reason}
            exclusions.append({name: value[name] for name in MATURITY_EXCLUDED_FIELDS})
        else:
            eligible.append(row)
    usage = {
        (row["game_id"], row["player_id"]): row for row in calculate_player_game_usage(eligible)
    }
    by_player_season = defaultdict(list)
    for row in eligible:
        by_player_season[row["player_id"], row["season"]].append(row)
    output = []
    for target in eligible:
        history = [
            row
            for row in by_player_season[target["player_id"], target["season"]]
            if row["game_id"] != target["game_id"] and row["kickoff_at"] < target["kickoff_at"]
        ]
        kickoff = target["kickoff_at"]
        partition = (
            "TRAIN"
            if kickoff < splits["training_end_at"]
            else "VALIDATION"
            if kickoff < splits["validation_end_at"]
            else "TEST"
        )
        value = dict(
            **{
                name: deepcopy(target[name])
                for name in (
                    "game_id",
                    "player_id",
                    "team_id",
                    "season",
                    "season_phase",
                    "week",
                    *parent.LINEAGE_FIELDS,
                    *EVIDENCE_ID_FIELDS,
                )
            },
            target_kickoff_at=kickoff,
            partition=partition,
            evaluation_class=EVALUATION_CLASS,
            dataset_version=VERSION,
            target_maturity_evidence_reference=evidence[target["game_id"]]["evidence_reference"],
            label_receiving_yards=target["receiving_yards"],
            history_lineage={},
        )
        for window, limit in WINDOW_SIZES.items():
            selected = history if limit is None else history[-limit:]
            value[f"{window}_games"] = len(selected)
            value.update(
                {
                    f"{window}_{name}": number
                    for name, number in _aggregate(
                        [usage[row["game_id"], row["player_id"]] for row in selected]
                    ).items()
                }
            )
            value["history_lineage"][window] = [
                _reference(row, evidence[row["game_id"]]) for row in selected
            ]
        output.append({name: value[name] for name in ROW_FIELDS})
    counts = Counter(row["season_games"] for row in output)
    excluded_reasons = Counter(row["exclusion_reason"] for row in exclusions)
    result = dict(
        dataset_version=VERSION,
        evaluation_class=EVALUATION_CLASS,
        parent_research_fingerprint=fingerprint,
        model_input_fields=list(MODEL_INPUT_FIELDS),
        label_field=LABEL_FIELD,
        split_configuration=splits,
        rows=output,
        maturity_exclusions=exclusions,
        maturity_evidence=[evidence[game] for game in sorted(evidence)],
        counts=dict(
            accepted_dr08_observations=len(accepted),
            dr08_excluded_observations=excluded_dr08,
            maturity_eligible_observations=len(eligible),
            maturity_excluded_observations=len(exclusions),
            dataset_rows=len(output),
            unique_players=len({row["player_id"] for row in output}),
            unique_games=len({row["game_id"] for row in output}),
            rows_by_season={
                str(season): sum(row["season"] == season for row in output)
                for season in sorted({row["season"] for row in accepted})
            },
            rows_by_partition={
                partition: sum(row["partition"] == partition for row in output)
                for partition in PARTITIONS
            },
            exclusions_by_reason={
                reason: excluded_reasons[reason] for reason in MATURITY_EXCLUSION_REASONS
            },
            observed_zero_label_count=sum(row[LABEL_FIELD] == 0 for row in output),
            negative_label_count=sum(row[LABEL_FIELD] < 0 for row in output),
        ),
        history_coverage=dict(
            cold_start_rows=counts[0],
            rows_with_1_2_prior=counts[1] + counts[2],
            rows_with_3_4_prior=counts[3] + counts[4],
            rows_with_at_least_5_prior=sum(count for size, count in counts.items() if size >= 5),
            undefined_feature_counts={
                name: sum(row[name] is None for row in output) for name in ANALYTICAL_FIELDS
            },
        ),
        upstream_coverage="NOT_CERTIFIED",
        identity_verification="CALLER_ASSERTED",
        maturity_verification="CALLER_ASSERTED",
    )
    result["dataset_fingerprint"] = build_source_record_hash(result)
    return result
