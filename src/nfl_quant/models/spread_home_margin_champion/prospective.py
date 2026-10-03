"""Thin, fail-closed dispatch to the frozen active model; no automatic fallback."""

from collections.abc import Mapping
from numbers import Integral

from nfl_quant.models.spread_home_margin_champion.definitions import (
    ACTIVE_MODEL_VERSION,
    validate_contract,
)
from nfl_quant.models.spread_home_margin_elo_v1.prospective import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    normalize_target,
    run_spread_home_margin_elo_v1_prospective,
)


def run_spread_home_margin_champion(
    engine, season, week, *, output_dir=DEFAULT_OUTPUT_DIR, artifact_dir=DEFAULT_ARTIFACT_DIR
):
    """Return the active model's original result, preserving output ownership."""
    validate_contract()
    season, week = normalize_target(season, week)
    result = run_spread_home_margin_elo_v1_prospective(
        engine, season, week, output_dir=output_dir, artifact_dir=artifact_dir
    )
    manifest = getattr(result, "manifest", None)
    if not isinstance(manifest, Mapping):
        raise ValueError("Active model manifest must be a mapping")
    expected = {
        "model_version": ACTIVE_MODEL_VERSION,
        "matrix_version": "game_matrix_v1",
        "historical_elo_version": "team_game_elo_context_v1",
        "prospective_elo_version": "team_game_elo_prospective_v1",
        "target_season": season,
        "target_week": week,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            raise ValueError(f"Incompatible active model manifest {key}")
    for key in ("target_season", "target_week", "target_rows"):
        value = manifest.get(key)
        if isinstance(value, bool) or not isinstance(value, Integral):
            raise ValueError(f"Active model manifest {key} must be an integer")
    if manifest["target_rows"] <= 0:
        raise ValueError("Active model manifest target_rows must be positive")
    return result
