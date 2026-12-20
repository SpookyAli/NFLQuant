import json
import math
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime

import numpy as np
import pytest

from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.research.receiving_yards_baselines.data import Data
from nfl_quant.research.receiving_yards_baselines.definitions import (
    CANDIDATES,
    EWM_ALPHAS,
    MODEL_INPUT_FIELDS,
    REAL_DATASET,
    REAL_PARENT,
    Binding,
    cohorts,
    cold_group,
)
from nfl_quant.research.receiving_yards_baselines.models import Fitted, fit_training
from nfl_quant.research.receiving_yards_baselines.preprocessing import Transform
from nfl_quant.research.receiving_yards_baselines.workflow import score_validation


def test_fourteen_candidates_and_approved_order():
    assert len(CANDIDATES) == 14
    assert len({c.identity for c in CANDIDATES}) == 14
    assert [c.alpha for c in CANDIDATES if c.family == "B6"] == [1000, 100, 10, 1, 0.1]


@pytest.mark.parametrize(
    "candidate,expected", [("B0", 0), ("B1", 1.75), ("B2", 6), ("B3", 10), ("B4", 6)]
)
def test_known_fixed_baselines(data, fitted, candidate, expected):
    scores = dict(score_validation(data, fitted).predictions)
    p = next(p for p in scores[candidate] if p.key == (5, 1))
    assert p.value == expected
    assert p.status == "NATIVE"


@pytest.mark.parametrize("alpha", EWM_ALPHAS)
def test_normalized_ordered_ewm(data, fitted, alpha):
    scores = dict(score_validation(data, fitted).predictions)
    actual = next(p.value for p in scores[f"B5:{alpha:g}"] if p.key == (5, 1))
    ys = [-6, 10, 20, 0]
    weights = [(1 - alpha) ** 3, (1 - alpha) ** 2, 1 - alpha, 1]
    assert actual == pytest.approx(
        sum(w * y for w, y in zip(weights, ys, strict=True)) / sum(weights)
    )
    assert actual != sum(ys) / len(ys)


def test_partial_windows_and_signed_native_predictions(data, fitted):
    # Validation player 2's signed earlier history is [-4,-3,-2,-1].
    scores = dict(score_validation(data, fitted).predictions)
    assert next(p.value for p in scores["B2"] if p.key == (5, 2)) == -2.5
    assert next(p.value for p in scores["B3"] if p.key == (5, 2)) == -2
    assert data.partition("TRAIN")[2]["l3_games"] == 1
    assert data.partition("TRAIN")[2]["l5_avg_receiving_yards"] == -6


@pytest.mark.parametrize(
    "n,mean,expected",
    [
        (0, None, ("A",)),
        (1, 0, ("A",)),
        (1, 0.001, ("A", "B")),
        (2, 2, ("A", "B")),
        (3, 1.999, ("A", "B")),
        (3, 2, ("A", "B", "C")),
        (5, 20, ("A", "B", "C")),
    ],
)
def test_cohort_boundaries_and_nesting(n, mean, expected):
    row = dict(season_games=n, season_avg_targets=mean)
    assert cohorts(row) == expected
    assert cohorts(dict(row, label_receiving_yards=999, position="WR")) == expected
    assert cohorts(dict(row, label_receiving_yards=-999, position="K")) == expected


@pytest.mark.parametrize("n,mean", [(1, None), (0, 0), (True, 1), (1, True), (1, -1)])
def test_bad_cohort_history_rejected(n, mean):
    with pytest.raises(ValueError):
        cohorts(dict(season_games=n, season_avg_targets=mean))


@pytest.mark.parametrize(
    "n,group", [(0, "0"), (1, "1-2"), (2, "1-2"), (3, "3-4"), (4, "3-4"), (5, "5+"), (99, "5+")]
)
def test_cold_start_groups(n, group):
    assert cold_group(dict(season_games=n)) == group


def test_season_reset_and_exact_fallback_bypasses_ridge(make_reports, monkeypatch):
    events = [
        dict(
            game=i,
            player=1,
            season=2024,
            kickoff=datetime(2024, 9, i, tzinfo=UTC),
            yards=-i,
            targets=1,
            receptions=1,
        )
        for i in (1, 2, 3)
    ]
    events.append(
        dict(
            game=9,
            player=1,
            season=2025,
            kickoff=datetime(2025, 9, 1, tzinfo=UTC),
            yards=100,
            targets=0,
            receptions=0,
        )
    )
    parent, report = make_reports(
        events,
        dict(
            training_end_at=datetime(2025, 1, 1, tzinfo=UTC),
            validation_end_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
    )
    context = Data.from_reports(parent, report, scope="SYNTHETIC")
    fit = fit_training(context)
    assert fit.mu == -2

    def forbidden(*args):
        raise AssertionError("Cold-start Ridge must be bypassed")

    monkeypatch.setattr(Transform, "apply", forbidden)
    scores = score_validation(context, fit)
    for name, predictions in scores.predictions:
        assert predictions[0].value == (0 if name == "B0" else -2)
        assert predictions[0].status == ("NATIVE" if name in ("B0", "B1") else "FALLBACK")


def test_fit_and_scoring_preserve_inputs_and_transforms(data, fitted, raw_reports):
    before = canonical_json({"parent": raw_reports[0], "dataset": raw_reports[1]})
    fit_before = fitted.document()
    assert score_validation(data, fitted).document() == score_validation(data, fitted).document()
    assert fitted.document() == fit_before
    assert canonical_json({"parent": raw_reports[0], "dataset": raw_reports[1]}) == before
    with pytest.raises(TypeError):
        data.rows[0]["label_receiving_yards"] = 55
    with pytest.raises(FrozenInstanceError):
        fitted.mu = 55


def test_deterministic_fit_and_serialization(data, fitted):
    other = fit_training(data)
    assert other.document() == fitted.document()
    assert Fitted.restore(fitted.document()).document() == fitted.document()
    assert all(len(r.coefficients) == 99 for r in fitted.ridge)
    assert all(math.isfinite(r.intercept) for r in fitted.ridge)


@pytest.mark.parametrize("partition", ["VALIDATION", "TEST", "unknown"])
def test_fitting_on_holdout_forbidden(data, partition):
    with pytest.raises(ValueError):
        fit_training(data, partition=partition)


@pytest.mark.parametrize("first_holdout_game", [5, 7])
def test_holdout_targets_cannot_change_fitted_parameters(raw_reports, first_holdout_game):
    # New genuine reports change only outcomes beyond TRAIN, while history/data hashes change.
    parent, dataset = deepcopy(raw_reports)
    for p in parent["accepted_observations"]:
        if p["game_id"] >= first_holdout_game:
            p["receiving_yards"] += 1000
    # Use synthetic builder to preserve genuine changed history/schema rather than patch averages.
    from nfl_quant.research.receiving_yards_dataset.builder import (
        build_retrospective_receiving_yards_dataset,
    )

    parent["research_fingerprint"] = build_source_record_hash(
        {k: v for k, v in parent.items() if k != "research_fingerprint"}
    )
    evidence = [
        dict(m, parent_research_fingerprint=parent["research_fingerprint"])
        for m in dataset["maturity_evidence"]
    ]
    changed = build_retrospective_receiving_yards_dataset(
        research_report=parent,
        maturity_evidence=evidence,
        split_configuration=dataset["split_configuration"],
    )
    a = fit_training(Data.from_reports(*raw_reports, scope="SYNTHETIC"))
    b = fit_training(Data.from_reports(parent, changed, scope="SYNTHETIC"))
    assert a.mu == b.mu and a.transform == b.transform and a.ridge == b.ridge


@pytest.mark.parametrize(
    "kind",
    [
        "parent",
        "dataset",
        "lineage",
        "future",
        "target",
        "player",
        "season",
        "sourcehash",
        "label",
        "feature",
    ],
)
def test_bound_parent_and_temporal_corruption_rejected(raw_reports, kind):
    parent, report = deepcopy(raw_reports)
    if kind == "parent":
        parent["research_fingerprint"] = "f" * 64
    elif kind == "dataset":
        report["dataset_fingerprint"] = "f" * 64
    else:
        row = report["rows"][-1]
        ref = row["history_lineage"]["season"][0]
        if kind == "lineage":
            ref["raw_player_stats_id"] += 100
        elif kind == "future":
            ref["kickoff_at"] = datetime(2099, 1, 1, tzinfo=UTC)
        elif kind == "target":
            ref["game_id"] = row["game_id"]
        elif kind == "player":
            ref["player_id"] = 999
        elif kind == "season":
            row["season"] += 1
        elif kind == "sourcehash":
            ref["source_record_hash"] = "f" * 64
        elif kind == "label":
            row["label_receiving_yards"] += 1
        else:
            row["l3_avg_targets"] += 1
        report["dataset_fingerprint"] = build_source_record_hash(
            {k: v for k, v in report.items() if k != "dataset_fingerprint"}
        )
    with pytest.raises(ValueError):
        Data.from_reports(parent, report, scope="SYNTHETIC")


def test_real_scope_cannot_relabel_synthetic_or_reverse(raw_reports):
    with pytest.raises(ValueError):
        Data.from_reports(*raw_reports, scope="REAL")
    with pytest.raises(ValueError):
        Binding(REAL_DATASET, REAL_PARENT, "SYNTHETIC")


def vector(targets=0.0, ratio=None):
    row = dict.fromkeys(MODEL_INPUT_FIELDS, 0.0)
    row.update(l3_games=3, l5_games=3, season_games=3)
    for window in ("l3", "l5", "season"):
        row[window + "_avg_targets"] = targets
        for metric in (
            "catch_rate",
            "yards_per_target",
            "yards_per_reception",
            "yards_per_carry",
            "yards_per_touch",
        ):
            row[window + "_" + metric] = ratio
    return row


def test_transform_known_medians_standardization_and_indicators():
    train = [vector(2, None), vector(4, None)]
    before = deepcopy(train)
    transform = Transform.fit(train, partition="TRAIN")
    out = transform.apply([vector(100, 0)])
    j = MODEL_INPUT_FIELDS.index("l3_avg_targets")
    assert out.shape == (1, 99) and out[0, j] == 97
    assert set(out[0, 51:]) == {0}
    assert np.all(transform.apply(train)[:, 51:][:, -1] == 1)
    assert 0 in transform.nonmissing_counts
    assert train == before
    assert all(s > 0 for s in transform.scales)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("season_games", True),
        ("l3_games", 4),
        ("l3_avg_targets", True),
        ("l3_avg_targets", None),
        ("l3_avg_targets", "2"),
        ("l3_catch_rate", np.nan),
        ("l3_catch_rate", np.inf),
    ],
)
def test_bad_estimator_types_nulls_and_counts(field, bad):
    row = vector()
    row[field] = bad
    with pytest.raises(ValueError):
        Transform.fit([row], partition="TRAIN")


def test_extra_estimator_field_rejected():
    with pytest.raises(ValueError):
        Transform.fit([dict(vector(), label_receiving_yards=3)], partition="TRAIN")


@pytest.mark.parametrize("partition", ["VALIDATION", "TEST"])
def test_preprocessor_holdout_fit_rejected(partition):
    with pytest.raises(ValueError):
        Transform.fit([vector()], partition=partition)


@pytest.mark.parametrize("change", ["width", "scale", "bool", "schema", "environment"])
def test_malformed_fitted_metadata_rejected(fitted, change):
    payload = json.loads(fitted.document())
    if change == "width":
        payload["ridge"][0]["coefficients"].pop()
    elif change == "scale":
        payload["transform"]["scales"][0] = 0
    elif change == "bool":
        payload["mu"] = True
    elif change == "schema":
        payload["input_fields"].reverse()
    else:
        payload["runtime"]["python"] = "unknown"
    payload["fingerprint"] = build_source_record_hash(
        {k: v for k, v in payload.items() if k != "fingerprint"}
    )
    with pytest.raises(ValueError):
        Fitted.restore(json.dumps(payload))


def test_ridge_is_unrestricted_signed_estimator(data, fitted):
    negative = replace(
        fitted,
        ridge=tuple(replace(r, coefficients=(0.0,) * 99, intercept=-7.0) for r in fitted.ridge),
    )
    for name, predictions in score_validation(data, negative).predictions:
        if name.startswith("B6:"):
            assert all(p.value == -7 for p in predictions)


def test_fit_counts_are_noncold_train_only(data, fitted):
    warm = [r for r in data.partition("TRAIN") if r["season_games"] >= 1]
    assert len(warm) == 6
    assert max(fitted.transform.nonmissing_counts) == 6
    assert fitted.transform.means[MODEL_INPUT_FIELDS.index("season_games")] == 2


@pytest.mark.parametrize("field", ["counts", "history_coverage"])
def test_changed_accounting_rejected(raw_reports, field):
    parent, report = deepcopy(raw_reports)
    if field == "counts":
        report[field]["unique_players"] = True
    else:
        report[field]["cold_start_rows"] += 1
    report["dataset_fingerprint"] = build_source_record_hash(
        {k: v for k, v in report.items() if k != "dataset_fingerprint"}
    )
    with pytest.raises(ValueError):
        Data.from_reports(parent, report, scope="SYNTHETIC")


@pytest.mark.parametrize("field", ["medians", "means", "scales", "nonmissing_counts"])
def test_transform_rejects_mutable_backing_collections(fitted, field):
    with pytest.raises(ValueError):
        replace(fitted.transform, **{field: list(getattr(fitted.transform, field))})


def test_fitted_parameters_reject_mutable_ridge_collection(fitted):
    with pytest.raises(ValueError):
        replace(fitted, ridge=list(fitted.ridge))


@pytest.mark.parametrize("field,bad", [("alpha", True), ("alpha", 1), ("positive", 0)])
def test_frozen_configuration_preserves_json_value_types(fitted, field, bad):
    payload = json.loads(fitted.document())
    config = next(
        c for c in payload["model_configurations"] if c["family"] == "B6" and c["alpha"] == 1.0
    )
    if field == "alpha":
        config[field] = bad
    else:
        config["estimator_options"][field] = bad
    payload["fingerprint"] = build_source_record_hash(
        {k: v for k, v in payload.items() if k != "fingerprint"}
    )
    with pytest.raises(ValueError, match="configuration"):
        Fitted.restore(json.dumps(payload))


def test_inflated_season_count_rejected_with_unchanged_history(raw_reports):
    parent, report = deepcopy(raw_reports)
    row = next(r for r in report["rows"] if r["game_id"] == 6 and r["player_id"] == 1)
    history_before = deepcopy(row["history_lineage"])
    analytics_before = {k: v for k, v in row.items() if "_avg_" in k}
    assert (row["l3_games"], row["l5_games"], row["season_games"]) == (3, 5, 5)
    row["season_games"] = 6
    report["dataset_fingerprint"] = build_source_record_hash(
        {k: v for k, v in report.items() if k != "dataset_fingerprint"}
    )
    assert row["history_lineage"] == history_before
    assert {k: v for k, v in row.items() if "_avg_" in k} == analytics_before
    with pytest.raises(ValueError, match="season game count differs from bound history"):
        Data.from_reports(parent, report, scope="SYNTHETIC")


@pytest.mark.parametrize(
    "history_games,expected",
    [
        (0, (0, 0, 0)),
        (1, (1, 1, 1)),
        (2, (2, 2, 2)),
        (3, (3, 3, 3)),
        (4, (3, 4, 4)),
        (5, (3, 5, 5)),
        (6, (3, 5, 6)),
        (7, (3, 5, 7)),
    ],
)
def test_valid_bound_history_counts_remain_accepted(raw_reports, history_games, expected):
    context = Data.from_reports(*raw_reports, scope="SYNTHETIC")
    row = next(r for r in context.rows if r["game_id"] == history_games + 1 and r["player_id"] == 1)
    assert tuple(row[w + "_games"] for w in ("l3", "l5", "season")) == expected
    assert tuple(len(row["history_lineage"][w]) for w in ("l3", "l5", "season")) == expected


@pytest.mark.parametrize(
    "actual_games,claimed_games,first_mismatch",
    [
        (1, 2, "l3"),
        (2, 3, "l3"),
        (3, 4, "l5"),
        (4, 5, "l5"),
        (5, 6, "season"),
        (6, 5, "season"),
        (7, 99, "season"),
    ],
)
def test_internally_consistent_counts_must_match_bound_history(
    raw_reports, actual_games, claimed_games, first_mismatch
):
    parent, report = deepcopy(raw_reports)
    row = next(
        r for r in report["rows"] if r["game_id"] == actual_games + 1 and r["player_id"] == 1
    )
    history_before = deepcopy(row["history_lineage"])
    row.update(
        l3_games=min(3, claimed_games),
        l5_games=min(5, claimed_games),
        season_games=claimed_games,
    )
    report["dataset_fingerprint"] = build_source_record_hash(
        {k: v for k, v in report.items() if k != "dataset_fingerprint"}
    )
    with pytest.raises(
        ValueError, match=rf"{first_mismatch} game count differs from bound history"
    ):
        Data.from_reports(parent, report, scope="SYNTHETIC")
    assert row["history_lineage"] == history_before


def test_fitted_artifact_rejects_a_different_runtime_source_identity(fitted, monkeypatch):
    from nfl_quant.research.receiving_yards_baselines import models

    original_document = fitted.document()
    successor_runtime = models.runtime_identity()
    previous_hash = successor_runtime["source"]["data.py"]
    successor_runtime["source"]["data.py"] = "0" * 64 if previous_hash != "0" * 64 else "1" * 64
    with monkeypatch.context() as patch:
        patch.setattr(models, "runtime_identity", lambda: deepcopy(successor_runtime))
        with pytest.raises(ValueError, match="environment/schema/configuration mismatch"):
            Fitted.restore(original_document)
    assert fitted.document() == original_document
    assert Fitted.restore(original_document).document() == original_document
