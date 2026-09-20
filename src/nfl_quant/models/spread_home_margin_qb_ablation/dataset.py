"""Paired arrays from V2 only, guarded against V1 population/shared-value drift."""

from numbers import Real

import numpy as np

from nfl_quant.features.team_game_qb_context.definitions import QB_CONTEXT_VERSION
from nfl_quant.models.game_feature_matrix.definitions import GAME_MODEL_MATRIX_VERSION
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    GAME_MODEL_MATRIX_V2_VERSION,
    QB_CONTEXT_FEATURE_COLUMNS,
)
from nfl_quant.models.game_feature_matrix_v2.validation import validate_parity
from nfl_quant.models.spread_home_margin.dataset import feature_array, prepare_training_rows


def paired_arrays(rows):
    if any(r["matrix_version"] != GAME_MODEL_MATRIX_V2_VERSION for r in rows):
        raise ValueError("Ablation requires Game Matrix V2 rows only")
    if any(r.get("qb_context_feature_version") != QB_CONTEXT_VERSION for r in rows):
        raise ValueError("Ablation requires qb_starter_context_v1 provenance")
    control = feature_array([{**r, "matrix_version": GAME_MODEL_MATRIX_VERSION} for r in rows])
    qb = np.empty((len(rows), len(QB_CONTEXT_FEATURE_COLUMNS)))
    for i, row in enumerate(rows):
        for j, field in enumerate(QB_CONTEXT_FEATURE_COLUMNS):
            if field not in row:
                raise ValueError(f"Missing QB predictor {field}")
            value = row[field]
            if value is not None and (isinstance(value, bool) or not isinstance(value, Real)):
                raise ValueError(f"Non-numeric QB predictor {field}")
            qb[i, j] = np.nan if value is None else value
            if np.isinf(qb[i, j]):
                raise ValueError(f"Infinite QB predictor {field}")
    return control, np.column_stack((control, qb))


def prepare_paired_rows(rows, reference_rows, seasons):
    selected = [r for r in rows if r["matrix_version"] == GAME_MODEL_MATRIX_V2_VERSION]
    # Reuse V1's eligibility, ordering, duplicate, target and temporal-type validation.
    prepared = prepare_training_rows(
        [{**r, "matrix_version": GAME_MODEL_MATRIX_VERSION} for r in selected], seasons
    )
    prepared = [{**r, "matrix_version": GAME_MODEL_MATRIX_V2_VERSION} for r in prepared]
    reference = prepare_training_rows(reference_rows, seasons)
    violations = validate_parity(reference, prepared, require_same_population=True)
    if violations:
        raise ValueError(f"Ablation population/shared-feature parity failed: {violations[:3]}")
    paired_arrays(prepared)
    return prepared
