"""Exact physical evidence/validation semantics against the accepted Git oracle."""

import copy
from datetime import timedelta

import pytest

from nfl_quant.core.players.synchronization import source
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.depth_chart_contract import SNAPSHOT_FIELDS, adapt_depth_chart

from .conftest import NOW, A, B, Engine, crosswalk, data


def snapshot(index=1, gsis=A, espn="123"):
    payload = dict.fromkeys(SNAPSHOT_FIELDS)
    payload.update(team="A", dt="2025-09-01T00:00:00Z", gsis_id=gsis, espn_id=espn)
    return dict(
        adapt_depth_chart(payload, source_partition_season=2025, observed_at=NOW),
        source_id=1,
        ingestion_run_id=13,
        raw_depth_chart_id=index,
        era="snapshot",
        run_parameters={"seasons": [2025]},
        run_finished_at=NOW,
    )


def run_populations(module, populations):
    engine = Engine(data(), source_module=module)
    engine.depth_populations = copy.deepcopy(populations)
    return module.load_inputs(engine, 1, [dict(season=2024, ingestion_run_id=53)]), engine


@pytest.mark.parametrize(
    "kind",
    ["empty", "weekly", "snapshot", "mixed", "reverse_only", "espn_only", "empty_id", "null_id"],
)
def test_complete_era_membership_and_physical_identity(original_source, kind):
    week, modern = crosswalk(index=17), snapshot(index=17)
    populations = {
        "empty": [[], [], [], []],
        "weekly": [[week], [], [week], []],
        "snapshot": [[], [modern], [], [modern]],
        "mixed": [[week], [modern], [week], [modern]],
        "reverse_only": [[week], [], [week, crosswalk(B, index=999)], []],
        "espn_only": [[week], [], [week, crosswalk(None, index=999)], []],
        "empty_id": [[crosswalk(espn="")], [], [crosswalk(espn="")], []],
        "null_id": [[crosswalk(espn=None)], [], [crosswalk(espn=None)], []],
    }[kind]
    expected, _ = run_populations(original_source, populations)
    actual, engine = run_populations(source, populations)
    assert actual == expected
    assert len(engine.depth_results) == 4
    if kind == "mixed":
        assert [(r["era"], r["raw_depth_chart_id"]) for r in actual["crosswalk"]] == [
            ("snapshot", 17),
            ("weekly", 17),
        ]
    for row in actual["crosswalk"]:
        assert list(row) == [
            "era",
            "raw_depth_chart_id",
            "source_partition_season",
            "source_record_hash",
            "ingestion_run_id",
            "gsis_id",
            "espn_id",
        ]


def test_direct_last_wins_keeps_seeds_from_every_overwritten_row(original_source):
    first, last = crosswalk(espn="111"), crosswalk(espn="222")
    populations = [[first, last], [], [last], []]
    expected, _ = run_populations(original_source, populations)
    actual, engine = run_populations(source, populations)
    assert actual == expected
    assert actual["crosswalk"][0]["espn_id"] == "222"
    assert [
        parameters["espn_ids"] for _, parameters in engine.calls if "espn_ids" in parameters
    ] == [[], [], ["111", "222"], ["111", "222"]]


@pytest.mark.parametrize("extra", [0.0, 1.0, False])
@pytest.mark.parametrize("last_valid", [False, True])
def test_equal_rows_keep_last_representation_and_final_hash_validation(
    original_source, extra, last_valid
):
    first = crosswalk()
    initial = 1 if extra == 1.0 else (-0.0 if type(extra) is float else 0)
    first_payload = dict(first["raw_payload"], numeric_extra=initial)
    last_payload = dict(first["raw_payload"], numeric_extra=extra)
    assert first_payload == last_payload
    assert build_source_record_hash(first_payload) != build_source_record_hash(last_payload)
    first.update(adapt_depth_chart(first_payload, source_partition_season=2024, observed_at=NOW))
    last = copy.deepcopy(first)
    last.update(adapt_depth_chart(last_payload, source_partition_season=2024, observed_at=NOW))
    retained_hash = last["source_record_hash"] if last_valid else first["source_record_hash"]
    first["source_record_hash"] = last["source_record_hash"] = retained_hash
    assert first == last
    populations = [[first], [], [last, copy.deepcopy(last)], []]
    if last_valid:
        expected, _ = run_populations(original_source, populations)
        actual, _ = run_populations(source, populations)
        assert actual == expected
    else:
        for module in (original_source, source):
            with pytest.raises(ValueError, match="Depth-chart crosswalk integrity mismatch"):
                run_populations(module, populations)


@pytest.mark.parametrize(
    "field",
    [
        "raw_payload",
        "run_parameters",
        "run_finished_at",
        "observed_at",
        "ingested_at",
        "gsis_id",
        "espn_id",
        "source_record_hash",
        "source_id",
        "ingestion_run_id",
        "depth_team",
    ],
)
def test_reverse_duplicate_comparison_covers_full_mapping(original_source, field):
    first = crosswalk()
    first["ingested_at"] = NOW
    changed = copy.deepcopy(first)
    if field == "raw_payload":
        changed[field]["unhashed_extra"] = True
    elif field == "run_parameters":
        changed[field]["other"] = True
    elif field in ("run_finished_at", "observed_at", "ingested_at"):
        changed[field] += timedelta(seconds=1)
    else:
        changed[field] = "different"
    for module in (original_source, source):
        with pytest.raises(ValueError, match="Depth-chart evidence changed during discovery"):
            run_populations(module, [[first], [], [changed], []])


@pytest.mark.parametrize(
    "mutation",
    [
        "hash",
        "projection",
        "partition",
        "run_seasons",
        "missing_raw_field",
        "run_clock",
        "observation_clock",
    ],
)
def test_unchanged_final_raw_validation_failures(original_source, mutation):
    row = crosswalk()
    if mutation == "hash":
        row["source_record_hash"] = "f" * 64
    elif mutation == "projection":
        row["gsis_id"] = B
    elif mutation == "partition":
        row["source_partition_season"] = 2023
    elif mutation == "run_seasons":
        row["run_parameters"] = {"seasons": []}
    elif mutation == "missing_raw_field":
        row["raw_payload"].pop("week")
    elif mutation == "run_clock":
        row["run_finished_at"] = NOW.replace(tzinfo=None)
    else:
        row["observed_at"] = NOW.replace(tzinfo=None)
    errors = []
    for module in (original_source, source):
        with pytest.raises(ValueError) as caught:
            run_populations(module, [[row], [], [row], []])
        errors.append((type(caught.value), str(caught.value)))
    assert errors[0] == errors[1]


def test_multiple_invalid_records_keep_final_sorted_validation_order(original_source):
    week, modern = crosswalk(), snapshot()
    week["run_parameters"] = {"seasons": [2020]}
    modern["source_record_hash"] = "f" * 64
    for module in (original_source, source):
        with pytest.raises(ValueError, match="Depth-chart crosswalk integrity mismatch"):
            run_populations(module, [[week], [modern], [week], [modern]])


def test_all_four_results_close_before_first_raw_validation(monkeypatch):
    engine = Engine(data())
    engine.inputs["crosswalk"] = [crosswalk()]
    adapter = source.adapt_depth_chart

    def validate(*args, **kwargs):
        assert len(engine.depth_results) == 4
        assert all(r.closed and r.server_cursor.closed for r in engine.depth_results)
        return adapter(*args, **kwargs)

    monkeypatch.setattr(source, "adapt_depth_chart", validate)
    source._load_depth_crosswalk(engine, 1, [A])


def test_empty_non_null_seed_is_preserved_even_when_projection_is_invalid(original_source):
    malformed = crosswalk(espn=None)
    malformed["espn_id"] = ""
    for module in (original_source, source):
        engine = Engine(data(), source_module=module)
        engine.depth_populations = [[malformed], [], [malformed], []]
        with pytest.raises(ValueError, match="Depth-chart crosswalk integrity mismatch"):
            module.load_inputs(engine, 1, [dict(season=2024, ingestion_run_id=53)])
        assert [p["espn_ids"] for sql, p in engine.calls if sql in module.DEPTH_SQL] == [
            [],
            [],
            [""],
            [""],
        ]


def test_reverse_conflict_closes_its_result_before_aborting():
    first, conflict = crosswalk(), crosswalk(espn="999")
    engine = Engine(data())
    engine.depth_populations = [[first], [], [conflict], []]
    with pytest.raises(ValueError, match="Depth-chart evidence changed during discovery"):
        source._load_depth_crosswalk(engine, 1, [A])
    assert len(engine.calls) == 3
    assert all(result.closed and result.server_cursor.closed for result in engine.depth_results)
