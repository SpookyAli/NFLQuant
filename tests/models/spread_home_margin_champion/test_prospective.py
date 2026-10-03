from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from nfl_quant.models.spread_home_margin import prospective as baseline
from nfl_quant.models.spread_home_margin_champion import prospective as p


def result():
    return SimpleNamespace(
        artifact_path="artifact",
        predictions_path="predictions",
        manifest_path="manifest",
        manifest=dict(
            model_version="spread_home_margin_ridge_elo_v1",
            matrix_version="game_matrix_v1",
            historical_elo_version="team_game_elo_context_v1",
            prospective_elo_version="team_game_elo_prospective_v1",
            target_season=2026,
            target_week=4,
            target_rows=16,
        ),
    )


@pytest.fixture
def dispatch(monkeypatch):
    active = Mock(return_value=result())
    rollback = Mock(side_effect=AssertionError("Rollback must never run"))
    monkeypatch.setattr(p, "run_spread_home_margin_elo_v1_prospective", active)
    monkeypatch.setattr(baseline, "run_spread_home_margin_ridge_v1_prospective", rollback)
    yield active
    rollback.assert_not_called()


def test_dispatch_preserves_result_and_manifest(dispatch, tmp_path):
    engine = object()
    original = deepcopy(dispatch.return_value.manifest)
    returned = p.run_spread_home_margin_champion(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=tmp_path / "art"
    )
    assert returned is dispatch.return_value
    assert returned.manifest == original
    dispatch.assert_called_once_with(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=tmp_path / "art"
    )
    assert list(tmp_path.iterdir()) == []


def test_defaults(dispatch):
    engine = object()
    p.run_spread_home_margin_champion(engine, 2026, 4)
    dispatch.assert_called_once_with(
        engine, 2026, 4, output_dir=p.DEFAULT_OUTPUT_DIR, artifact_dir=p.DEFAULT_ARTIFACT_DIR
    )
    assert (
        str(p.DEFAULT_OUTPUT_DIR).replace("\\", "/")
        == "outputs/models/spread_home_margin_elo_v1/prospective"
    )
    assert (
        str(p.DEFAULT_ARTIFACT_DIR).replace("\\", "/")
        == "artifacts/spread_home_margin_elo_v1/prospective"
    )


@pytest.mark.parametrize("key", list(result().manifest))
def test_missing_manifest_fields(dispatch, key):
    del dispatch.return_value.manifest[key]
    with pytest.raises(ValueError):
        p.run_spread_home_margin_champion(object(), 2026, 4)


@pytest.mark.parametrize(
    "key,value",
    [
        ("model_version", "spread_home_margin_ridge_v1"),
        ("matrix_version", "wrong"),
        ("historical_elo_version", "wrong"),
        ("prospective_elo_version", "wrong"),
        ("target_season", 2025),
        ("target_week", 5),
        ("target_rows", 0),
        ("target_rows", -1),
        ("target_rows", True),
        ("target_rows", 16.0),
        ("target_rows", "16"),
        ("target_season", 2026.0),
        ("target_week", 4.0),
    ],
)
def test_incompatible_manifest(dispatch, key, value):
    dispatch.return_value.manifest[key] = value
    with pytest.raises(ValueError):
        p.run_spread_home_margin_champion(object(), 2026, 4)


@pytest.mark.parametrize("manifest", [None, [], "invalid"])
def test_malformed_manifest(dispatch, manifest):
    dispatch.return_value.manifest = manifest
    with pytest.raises(ValueError, match="mapping"):
        p.run_spread_home_margin_champion(object(), 2026, 4)


def test_exception_propagates_without_fallback(dispatch):
    error = RuntimeError("Missing prospective Elo")
    dispatch.side_effect = error
    with pytest.raises(RuntimeError) as caught:
        p.run_spread_home_margin_champion(object(), 2026, 4)
    assert caught.value is error
    dispatch.assert_called_once()


def test_drift_prevents_dispatch(dispatch, monkeypatch):
    from nfl_quant.models.spread_home_margin_champion import definitions as d

    monkeypatch.setattr(d.elo, "MODEL_VERSION", "drift")
    with pytest.raises(ValueError):
        p.run_spread_home_margin_champion(object(), 2026, 4)
    dispatch.assert_not_called()
