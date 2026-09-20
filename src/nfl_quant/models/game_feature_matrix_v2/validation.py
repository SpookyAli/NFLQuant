"""Independent V1 base checks, QB source comparisons, and shared-feature parity."""

from collections import Counter
from datetime import datetime
from math import isfinite

from nfl_quant.features.team_game_qb_context.definitions import (
    PREDICTIVE_FEATURE_COLUMNS,
    QB_CONTEXT_VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.builder import semantic_fingerprint as v1_fingerprint
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_METADATA_FIELDS,
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
    MODEL_TARGET_COLUMNS,
)
from nfl_quant.models.game_feature_matrix.validation import validate_matrix as validate_v1
from nfl_quant.models.game_feature_matrix_v2.builder import semantic_fingerprint
from nfl_quant.models.game_feature_matrix_v2.definitions import (
    GAME_MODEL_MATRIX_V2_VERSION,
    MATRIX_FIELDS_V2,
    MODEL_FEATURE_COLUMNS_V2,
    QB_CONTEXT_FEATURE_COLUMNS,
)

PARITY_FIELDS = tuple(
    dict.fromkeys((*GAME_METADATA_FIELDS, *MODEL_FEATURE_COLUMNS, *MODEL_TARGET_COLUMNS))
)


def validate_parity(v1_rows, v2_rows, *, require_same_population=False):
    violations = []
    for rows in (v1_rows, v2_rows):
        if len({r["game_id"] for r in rows}) != len(rows):
            violations.append({"game_id": None, "violation": "Duplicate parity game identity"})
    left, right = ({r["game_id"]: r for r in rows} for rows in (v1_rows, v2_rows))
    if require_same_population and left.keys() != right.keys():
        violations.append({"game_id": None, "violation": "V1/V2 game populations differ"})
    for game_id in sorted(left.keys() & right.keys()):
        for field in PARITY_FIELDS:
            if (
                field not in left[game_id]
                or field not in right[game_id]
                or left[game_id][field] != right[game_id][field]
            ):
                violations.append(
                    {"game_id": game_id, "violation": f"V1/V2 parity {field} mismatch"}
                )
    return violations


def validate_matrix(sources, stored, v1_rows):
    violations, projected = [], []
    by_source = {s["game"]["game_id"]: s for s in sources}

    def report(game_id, message):
        violations.append({"game_id": game_id, "violation": message})

    # Fail with a validation report instead of letting max() compare malformed clocks.
    for source in sources:
        for name in ("home", "away", "home_qb", "away_qb"):
            upstream = source[name]
            if upstream is not None:
                stamp = upstream.get("updated_at")
                if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
                    report(source["game"]["game_id"], f"{name} source timestamp invalid")
    if violations:
        return validation_summary(violations, stored, v1_rows)

    for row in stored:
        game_id = row["game_id"]
        source = by_source.get(game_id)
        # Reuse independent V1 field/target checks by projecting only its version/provenance.
        base = {**row, "matrix_version": GAME_MODEL_MATRIX_VERSION}
        if source and source["home"] and source["away"]:
            base["source_max_updated_at"] = max(
                source["home"]["updated_at"], source["away"]["updated_at"]
            )
        try:
            base["source_fingerprint"] = v1_fingerprint(base)
        except KeyError, ValueError, TypeError:
            report(game_id, "Invalid base fingerprint inputs")
        projected.append(base)
        if row.get("matrix_version") != GAME_MODEL_MATRIX_V2_VERSION:
            report(game_id, "Wrong matrix version")
        if row.get("qb_context_feature_version") != QB_CONTEXT_VERSION:
            report(game_id, "Wrong QB context version")
        for field in MODEL_FEATURE_COLUMNS_V2:
            value = row.get(field)
            if field not in row or (
                value is not None and (not isinstance(value, (int, float)) or not isfinite(value))
            ):
                report(game_id, f"Nonfinite or missing predictor column {field}")
        if source is None:
            continue
        if source["qb_pair_count"] != 2:
            report(game_id, "Expected two QB source rows")
        stamps = []
        for side, other in (("home", "away"), ("away", "home")):
            qb, game = source[f"{side}_qb"], source["game"]
            if qb is None:
                report(game_id, f"Missing {side} QB row")
                continue
            expected = {
                "game_id": game_id,
                "team_id": game[f"{side}_team_id"],
                "opponent_team_id": game[f"{other}_team_id"],
                "target_kickoff_at": game["kickoff_at"],
                "feature_version": QB_CONTEXT_VERSION,
            }
            for field, value in expected.items():
                if qb.get(field) != value:
                    report(game_id, f"{side} QB {field} mismatch")
            if qb["is_home"] is not (side == "home"):
                report(game_id, f"{side} QB orientation mismatch")
            if qb["qb1_resolution_status"] not in ("resolved", "missing", "ambiguous"):
                report(game_id, f"{side} QB status invalid")
            for field in PREDICTIVE_FEATURE_COLUMNS:
                value = qb.get(field)
                if field not in qb or row.get(f"{side}_{field}") != value:
                    report(game_id, f"{side} QB {field} pivot mismatch")
                valid = value is None and field != "team_qb1_changes_season_prior"
                if value is not None and not isinstance(value, bool):
                    if field == "qb1_season_share_prior":
                        valid = (
                            isinstance(value, (int, float)) and isfinite(value) and 0 <= value <= 1
                        )
                    else:
                        valid = isinstance(value, int) and value >= 0
                        if field == "qb1_changed_from_previous_game":
                            valid = valid and value in (0, 1)
                if not valid:
                    report(game_id, f"{side} QB {field} invalid")
            if row.get(f"{side}_qb_source_fingerprint") != qb["source_fingerprint"]:
                report(game_id, f"{side} QB fingerprint mismatch")
            if not isinstance(qb["source_fingerprint"], str) or not qb["source_fingerprint"]:
                report(game_id, f"{side} QB fingerprint absent")
            if not isinstance(qb["updated_at"], datetime) or qb["updated_at"].utcoffset() is None:
                report(game_id, f"{side} QB timestamp invalid")
            else:
                stamps.append(qb["updated_at"])
        if len(stamps) == 2:
            if row.get("qb_source_max_updated_at") != max(stamps):
                report(game_id, "QB max timestamp mismatch")
            pbp_stamps = [source[s]["updated_at"] for s in ("home", "away") if source[s]]
            if row.get("source_max_updated_at") != max(*stamps, *pbp_stamps):
                report(game_id, "Combined max timestamp mismatch")
        try:
            if row["source_fingerprint"] != semantic_fingerprint(row):
                report(game_id, "V2 semantic fingerprint mismatch")
        except KeyError, ValueError, TypeError, AttributeError:
            report(game_id, "Invalid V2 fingerprint inputs")
    violations.extend(validate_v1(sources, projected))
    return validation_summary(violations, stored, v1_rows)


def validation_summary(violations, stored, v1_rows):
    """Require counterpart rows so missing V1 coverage cannot produce a parity pass."""
    parity = validate_parity(v1_rows, stored, require_same_population=True)
    violations.extend(parity)
    return {
        "violations": violations,
        "parity_violations": parity,
        "rows_by_season": dict(Counter(r["season"] for r in stored)),
        "qb_missingness": {
            season: {
                f: sum(r.get(f) is None for r in stored if r["season"] == season)
                for f in QB_CONTEXT_FEATURE_COLUMNS
            }
            for season in sorted({r["season"] for r in stored})
        },
    }


def no_op_snapshot(rows):
    return {
        str(r["game_id"]): {
            "values_hash": build_source_record_hash({f: r[f] for f in MATRIX_FIELDS_V2}),
            "updated_at": r["updated_at"].isoformat(),
        }
        for r in rows
    }
