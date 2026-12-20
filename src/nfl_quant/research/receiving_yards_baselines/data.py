"""Immutable transport snapshots and fail-closed DR-08/09 boundary validation.

No builder is called. Existing schemas/PA arithmetic are reused; this validator
checks supplied artifacts and lineage without producing replacement features.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from nfl_quant.features.player_game_usage.calculator import calculate_player_game_usage
from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse.player_stats_contract import integer
from nfl_quant.research.player_observations import definitions as pd
from nfl_quant.research.receiving_yards_dataset import definitions as dd

from .definitions import Binding, cohorts, feature_values, key, timestamp


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(freeze(v) for v in value)
    return value


@dataclass(frozen=True, init=False)
class Data:
    binding: Binding
    rows: tuple
    parents: object

    @classmethod
    def from_reports(cls, parent, dataset, *, scope):
        if not isinstance(parent, Mapping) or not isinstance(dataset, Mapping):
            raise ValueError("Expected complete report mappings")
        # JSON transport copy owns all nested state and normalizes supported datetimes.
        parent = json.loads(canonical_json(parent))
        dataset = json.loads(canonical_json(dataset))
        for report, fields, fp in (
            (parent, pd.REPORT_FIELDS, "research_fingerprint"),
            (dataset, dd.REPORT_FIELDS, "dataset_fingerprint"),
        ):
            if (
                set(report) != set(fields)
                or build_source_record_hash({k: v for k, v in report.items() if k != fp})
                != report[fp]
            ):
                raise ValueError("Report schema or semantic fingerprint mismatch")
        binding = Binding(dataset["dataset_fingerprint"], parent["research_fingerprint"], scope)
        if dataset["parent_research_fingerprint"] != binding.parent:
            raise ValueError("Wrong parent binding")
        if (
            parent["research_contract_version"] != pd.VERSION
            or parent["evaluation_class"] != pd.EVALUATION_CLASS
            or parent["snapshot_reconciled"] is not True
            or parent["identity_verification"] != "CALLER_ASSERTED"
            or parent["upstream_coverage"] != "NOT_CERTIFIED"
            or dataset["dataset_version"] != dd.VERSION
            or dataset["evaluation_class"] != pd.EVALUATION_CLASS
            or dataset["maturity_verification"] != "CALLER_ASSERTED"
            or dataset["identity_verification"] != "CALLER_ASSERTED"
            or dataset["upstream_coverage"] != "NOT_CERTIFIED"
            or dataset["model_input_fields"] != list(dd.MODEL_INPUT_FIELDS)
            or dataset["label_field"] != dd.LABEL_FIELD
        ):
            raise ValueError("Unapproved report contract or classification")
        parents = {}
        raw_ids = set()
        for rows, fields in (
            (parent["accepted_observations"], pd.ACCEPTED_FIELDS),
            (parent["excluded_observations"], pd.EXCLUDED_FIELDS),
        ):
            for row in rows:
                if set(row) != set(fields):
                    raise ValueError("Parent observation schema")
                for field in pd.STAT_FIELDS:
                    integer(
                        row[field], field, -(2**31) if field.endswith("yards") else 0, 2**31 - 1
                    )
                rid = integer(row["raw_player_stats_id"], "RAW ID", 1, 2**63 - 1)
                if rid in raw_ids:
                    raise ValueError("Duplicate parent RAW ID")
                raw_ids.add(rid)
        for row in parent["accepted_observations"]:
            k = key(row)
            if k in parents or row["season_phase"] != "regular":
                raise ValueError("Duplicate parent key or invalid phase")
            timestamp(row["kickoff_at"])
            parents[k] = row
        maturity = {}
        for assertion in dataset["maturity_evidence"]:
            if (
                set(assertion) != set(dd.MATURITY_FIELDS)
                or assertion["game_id"] in maturity
                or assertion["parent_research_fingerprint"] != binding.parent
                or assertion["is_final"] is not True
                or assertion["statistics_final"] is not True
                or not isinstance(assertion["evidence_reference"], str)
                or not assertion["evidence_reference"].strip()
            ):
                raise ValueError("Maturity binding mismatch")
            maturity[assertion["game_id"]] = assertion["evidence_reference"]
        if set(maturity) != {k[0] for k in parents} or dataset["maturity_exclusions"]:
            raise ValueError("Policy requires exact fully mature bound scope")
        rows = dataset["rows"]
        keys = [key(r) for r in rows]
        if len(keys) != len(set(keys)) or set(keys) != set(parents):
            raise ValueError("Dataset population/grain mismatch")
        splits = dataset["split_configuration"]
        if set(splits) != set(dd.SPLIT_FIELDS):
            raise ValueError("Split schema mismatch")
        start, end = (timestamp(splits[f]) for f in dd.SPLIT_FIELDS)
        if start >= end:
            raise ValueError("Split ordering")
        if scope == "REAL" and (
            start.isoformat() != "2025-07-01T00:00:00+00:00"
            or end.isoformat() != "2026-07-01T00:00:00+00:00"
        ):
            raise ValueError("Approved split mismatch")
        groups = defaultdict(list)
        for k, p in parents.items():
            groups[p["player_id"], p["season"]].append(k)
        for group in groups.values():
            group.sort(key=lambda k: (timestamp(parents[k]["kickoff_at"]), k[0]))
        usage = {key(r): r for r in calculate_player_game_usage(parents.values())}
        order = []
        games = {}
        for row in rows:
            if set(row) != set(dd.ROW_FIELDS):
                raise ValueError("Unexpected dataset row fields")
            k = key(row)
            p = parents[k]
            feature_values({f: row[f] for f in dd.MODEL_INPUT_FIELDS})
            cohorts(row)
            kickoff = timestamp(row["target_kickoff_at"])
            order.append((kickoff, *k))
            expected_partition = (
                "TRAIN" if kickoff < start else ("VALIDATION" if kickoff < end else "TEST")
            )
            if row["partition"] != expected_partition or kickoff != timestamp(p["kickoff_at"]):
                raise ValueError("Partition or kickoff mismatch")
            metadata = (row["season"], row["week"], kickoff, row["partition"])
            if k[0] in games and games[k[0]] != metadata:
                raise ValueError("Conflicting game metadata/partition")
            games[k[0]] = metadata
            if any(
                row[f] != p[f]
                for f in (
                    *pd.LINEAGE_FIELDS,
                    *dd.EVIDENCE_ID_FIELDS,
                    "season",
                    "week",
                    "team_id",
                    "season_phase",
                )
            ):
                raise ValueError("Target lineage mismatch")
            if (
                row["evaluation_class"] != dd.EVALUATION_CLASS
                or row["dataset_version"] != dd.VERSION
            ):
                raise ValueError("Row classification mismatch")
            label = integer(row[dd.LABEL_FIELD], "label", -(2**31), 2**31 - 1)
            if (
                label != p["receiving_yards"]
                or row["target_maturity_evidence_reference"] != maturity[k[0]]
            ):
                raise ValueError("Label or target maturity mismatch")
            history = [
                h
                for h in groups[k[1], p["season"]]
                if h[0] != k[0] and timestamp(parents[h]["kickoff_at"]) < kickoff
            ]
            if set(row["history_lineage"]) != set(dd.WINDOW_SIZES):
                raise ValueError("History window keys")
            for window, limit in dd.WINDOW_SIZES.items():
                chosen = history if limit is None else history[-limit:]
                if row[f"{window}_games"] != len(chosen):
                    raise ValueError(f"{window} game count differs from bound history")
                refs = row["history_lineage"][window]
                if [key(ref) for ref in refs] != chosen:
                    raise ValueError("Target/future/player/season/window history mismatch")
                for ref in refs:
                    h = parents[key(ref)]
                    if (
                        set(ref) != set(dd.OBSERVATION_REFERENCE_FIELDS)
                        or any(
                            ref[f] != h[f]
                            for f in dd.OBSERVATION_REFERENCE_FIELDS
                            if f != "maturity_evidence_reference"
                        )
                        or ref["maturity_evidence_reference"] != maturity[h["game_id"]]
                    ):
                        raise ValueError("Exact parent history lineage mismatch")
                totals = {m: sum(usage[h][m] for h in chosen) for m in dd.AVERAGE_METRICS}
                expected = {
                    "avg_" + m: v / len(chosen) if chosen else None for m, v in totals.items()
                }
                expected.update(
                    {
                        m: totals[a] / totals[b] if totals[b] else None
                        for m, (a, b) in dd.RATIO_METRICS.items()
                    }
                )
                if any(row[window + "_" + m] != v for m, v in expected.items()):
                    raise ValueError("Feature differs from exact historical observations")
        if order != sorted(order):
            raise ValueError("Noncanonical dataset row ordering")
        counts = dataset["counts"]
        if set(counts) != set(dd.COUNT_FIELDS):
            raise ValueError("Dataset count schema mismatch")
        for field, value in counts.items():
            for count in value.values() if isinstance(value, dict) else (value,):
                integer(count, field, 0, 2**63 - 1)
        if any(
            counts[f] != v
            for f, v in {
                "dataset_rows": len(rows),
                "unique_players": len({k[1] for k in keys}),
                "unique_games": len(games),
                "accepted_dr08_observations": len(parents),
                "maturity_eligible_observations": len(rows),
                "maturity_excluded_observations": 0,
                "dr08_excluded_observations": len(parent["excluded_observations"]),
                "observed_zero_label_count": sum(r[dd.LABEL_FIELD] == 0 for r in rows),
                "negative_label_count": sum(r[dd.LABEL_FIELD] < 0 for r in rows),
            }.items()
        ) or counts["rows_by_partition"] != {
            name: sum(r["partition"] == name for r in rows) for name in dd.PARTITIONS
        }:
            raise ValueError("Dataset accounting mismatch")
        if Counter(r["raw_player_stats_id"] for r in rows) != Counter(
            p["raw_player_stats_id"] for p in parents.values()
        ):
            raise ValueError("Dataset RAW identity mismatch")
        if counts["rows_by_season"] != {
            str(s): sum(r["season"] == s for r in rows)
            for s in sorted({p["season"] for p in parents.values()})
        } or counts["exclusions_by_reason"] != dict.fromkeys(dd.MATURITY_EXCLUSION_REASONS, 0):
            raise ValueError("Season or exclusion accounting mismatch")
        depths = Counter(r["season_games"] for r in rows)
        expected_coverage = dict(
            cold_start_rows=depths[0],
            rows_with_1_2_prior=depths[1] + depths[2],
            rows_with_3_4_prior=depths[3] + depths[4],
            rows_with_at_least_5_prior=sum(v for n, v in depths.items() if n >= 5),
            undefined_feature_counts={
                f: sum(r[f] is None for r in rows) for f in dd.ANALYTICAL_FIELDS
            },
        )
        if dataset["history_coverage"] != expected_coverage:
            raise ValueError("History coverage accounting mismatch")
        instance = object.__new__(cls)
        object.__setattr__(instance, "binding", binding)
        object.__setattr__(instance, "rows", freeze(rows))
        object.__setattr__(instance, "parents", freeze(parents))
        return instance

    def partition(self, name):
        if name not in dd.PARTITIONS:
            raise ValueError("Unknown partition")
        return tuple(r for r in self.rows if r["partition"] == name)
