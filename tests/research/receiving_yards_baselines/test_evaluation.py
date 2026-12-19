import numpy as np
import pytest

from nfl_quant.research.receiving_yards_baselines.evaluation import (
    BootstrapConfig,
    Prediction,
    bootstrap,
    comparison,
    diagnostic_slices,
    matched,
    metrics,
)


def example():
    rows = [
        dict(game_id=1, player_id=1, label_receiving_yards=-2),
        dict(game_id=2, player_id=2, label_receiving_yards=0),
        dict(game_id=3, player_id=1, label_receiving_yards=10),
    ]
    ps = [
        Prediction(1, 1, -3, "NATIVE"),
        Prediction(2, 2, 2, "FALLBACK"),
        Prediction(3, 1, None, "UNSUPPORTED", "source missing"),
    ]
    return rows, ps


def test_metrics_and_coverage_known_values():
    rows, predictions = example()
    m = metrics(rows, predictions)
    assert m["MAE"] == 1.5 and m["RMSE"] == pytest.approx(np.sqrt(2.5))
    assert m["mean_signed_error"] == 0.5
    assert m["prediction_coverage"] == 2 / 3
    assert m["native_coverage"] == m["fallback_coverage"] == 1 / 3
    assert m["unsupported_by_reason"] == {"source missing": 1}
    assert m["sample_count"] == 3 and m["scored_count"] == 2
    assert m["player_count"] == 2 and m["game_count"] == 3


def test_empty_slice_metrics_null_and_counts_zero():
    m = metrics([], [])
    assert m["sample_count"] == m["scored_count"] == 0
    assert all(
        m[k] is None
        for k in ("MAE", "RMSE", "mean_signed_error", "prediction_coverage", "native_coverage")
    )


def test_missing_predictions_and_duplicate_keys():
    rows, ps = example()
    assert metrics(rows, ps[:1])["unsupported_by_reason"] == {"MISSING_PREDICTION": 2}
    with pytest.raises(ValueError):
        metrics(rows, ps + ps[:1])
    with pytest.raises(ValueError):
        metrics(rows + rows[:1], ps)
    with pytest.raises(ValueError):
        metrics(rows, [Prediction(999, 1, 0, "NATIVE")])


def test_matched_rows_identical_population_and_sign():
    rows, left = example()
    right = [Prediction(1, 1, -2, "NATIVE"), Prediction(3, 1, 10, "NATIVE")]
    c = comparison(rows, left, right)
    assert c["matched_keys"] == [[1, 1]]
    assert c["matched_comparator"]["sample_count"] == c["matched_candidate"]["sample_count"] == 1
    assert c["MAE_improvement"] == c["RMSE_improvement"] == 1
    assert c["unmatched_count"] == 2


@pytest.mark.parametrize(
    "value,status,reason",
    [
        (np.nan, "NATIVE", None),
        (np.inf, "NATIVE", None),
        (True, "NATIVE", None),
        (None, "NATIVE", None),
        (0, "UNSUPPORTED", "missing"),
        (None, "UNSUPPORTED", None),
        (0, "other", None),
    ],
)
def test_bad_predictions_rejected(value, status, reason):
    with pytest.raises(ValueError):
        Prediction(1, 1, value, status, reason)


def test_bootstrap_deterministic_paired_two_cluster_sampling():
    rows = [
        dict(game_id=g, player_id=p, label_receiving_yards=g - p) for g in (1, 2) for p in (1, 2)
    ]
    ps = [Prediction(r["game_id"], r["player_id"], 0, "NATIVE") for r in rows]
    config = BootstrapConfig(80, True)
    a = bootstrap(rows, ps, ps, scope="SYNTHETIC", config=config)
    b = bootstrap(
        list(reversed(rows)),
        list(reversed(ps)),
        list(reversed(ps)),
        scope="SYNTHETIC",
        config=config,
    )
    assert a == b
    assert a["seed"] == 42 and a["valid_resamples"] == 80
    assert a["intervals"]["MAE_improvement"] == [0, 0]
    assert a["intervals"]["RMSE_improvement"] == [0, 0]
    assert a["player_clusters"] == a["game_clusters"] == 2


def test_sparse_bootstrap_unavailable():
    rows = [dict(game_id=1, player_id=1, label_receiving_yards=0)]
    ps = [Prediction(1, 1, 0, "NATIVE")]
    result = bootstrap(rows, ps, ps, scope="SYNTHETIC", config=BootstrapConfig(2, True))
    assert result["status"] == "UNAVAILABLE" and result["intervals"] is None
    assert result["attempts"] == 0


def test_zero_weight_draws_terminate_at_approved_limit(monkeypatch):
    rows = [dict(game_id=i, player_id=i, label_receiving_yards=0) for i in (1, 2)]
    ps = [Prediction(i, i, 0, "NATIVE") for i in (1, 2)]

    class EmptyDraws:
        turn = 0

        def integers(self, high, size):
            value = self.turn % 2
            self.turn += 1
            return np.full(size, value)

    monkeypatch.setattr(np.random, "default_rng", lambda seed: EmptyDraws())
    r = bootstrap(rows, ps, ps, scope="SYNTHETIC", config=BootstrapConfig(3, True))
    assert r["status"] == "UNAVAILABLE"
    assert r["attempts"] == r["discarded_zero_weight"] == 30
    assert r["valid_resamples"] == 0


def test_production_bootstrap_configuration_is_fixed():
    assert BootstrapConfig().resamples == 10000
    with pytest.raises(ValueError):
        BootstrapConfig(10)
    with pytest.raises(ValueError):
        BootstrapConfig(True, True)
    with pytest.raises(ValueError):
        bootstrap([], [], [], scope="REAL", config=BootstrapConfig(10, True))


def test_diagnostic_slices_preserve_eligibility(data):
    slices = diagnostic_slices(data, "VALIDATION", positions={(5, 1): "WR"})
    assert {
        "cohort:A",
        "cohort:B",
        "cohort:C",
        "label:negative",
        "label:zero",
        "label:positive",
        "history:0",
        "history:5+",
        "position:UNKNOWN",
    } <= slices.keys()
    altered = diagnostic_slices(data, "VALIDATION", positions={(5, 1): "K"})
    assert slices["cohort:B"] == altered["cohort:B"]
    assert sum(len(slices["label:" + s]) for s in ("negative", "zero", "positive")) == 4


def test_bootstrap_snapshots_generator_inputs_once():
    rows = [
        dict(game_id=g, player_id=p, label_receiving_yards=g - p) for g in (1, 2) for p in (1, 2)
    ]
    predictions = [Prediction(r["game_id"], r["player_id"], 0, "NATIVE") for r in rows]
    config = BootstrapConfig(12, True)
    expected = bootstrap(rows, predictions, predictions, scope="SYNTHETIC", config=config)
    actual = bootstrap(
        iter(rows), iter(predictions), iter(predictions), scope="SYNTHETIC", config=config
    )
    assert actual == expected
    assert actual["point_comparison"]["matched_candidate"]["sample_count"] == 4


def test_matched_comparison_accepts_one_shot_population():
    rows, predictions = example()
    expected = matched(rows, predictions, predictions)
    assert matched(iter(rows), iter(predictions), iter(predictions)) == expected
