"""Strict in-memory joins and shared complete-case eligibility for both arms."""

from collections import Counter, defaultdict
from datetime import datetime
from numbers import Real

import numpy as np
from sqlalchemy import bindparam, text

from nfl_quant.features.team_game_availability.definitions import PREDICTORS
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.definitions import GAME_MODEL_MATRIX_VERSION
from nfl_quant.models.spread_home_margin.dataset import feature_array, prepare_training_rows
from nfl_quant.models.spread_home_margin_availability_ablation.definitions import (
    AVAILABILITY_COLUMNS,
    AVAILABILITY_VERSION,
    validate_feature_contract,
)

LOAD_AVAILABILITY_SQL = text("""
    SELECT a.* FROM features.team_game_availability a
    JOIN models.game_feature_matrix m ON m.game_id = a.game_id
    WHERE m.matrix_version = :matrix_version AND m.season IN :seasons
      AND m.game_status = 'final' AND m.target_home_margin IS NOT NULL
      AND a.feature_version = :availability_version
    ORDER BY a.game_id, a.team_id
""").bindparams(bindparam("seasons", expanding=True))


def load_availability_rows(connection, seasons):
    return [
        dict(row)
        for row in connection.execute(
            LOAD_AVAILABILITY_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(seasons),
                "availability_version": AVAILABILITY_VERSION,
            },
        ).mappings()
    ]


def numeric(value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        return False
    try:
        return bool(np.isfinite(float(value)))
    except OverflowError, ValueError:
        return False


def paired_arrays(rows):
    validate_feature_contract()
    control = feature_array(rows)
    extra = np.empty((len(rows), len(AVAILABILITY_COLUMNS)), dtype=float)
    for i, row in enumerate(rows):
        for j, field in enumerate(AVAILABILITY_COLUMNS):
            value = row.get(field)
            if not numeric(value):
                raise ValueError(f"Availability complete-case violation: {field}")
            extra[i, j] = value
    return control, np.column_stack((control, extra))


def experiment_fingerprint(rows):
    ordered = sorted(rows, key=lambda r: (r["kickoff_at"], r["game_id"]))
    return build_source_record_hash(
        {
            "eligible_games": [
                [
                    r["game_id"],
                    r["source_fingerprint"],
                    r["home_availability_source_fingerprint"],
                    r["away_availability_source_fingerprint"],
                    float(r["target_home_margin"]),
                ]
                for r in ordered
            ]
        }
    )


def prepare_cohort(matrix_rows, availability_rows, cohort):
    """Integrity failures raise; explicit coverage/nonfinite exclusions are persisted."""
    validate_feature_contract()
    matrix = prepare_training_rows(matrix_rows, cohort.seasons)
    game_ids = {r["game_id"] for r in matrix}
    by_game = defaultdict(list)
    for row in availability_rows:
        if row["game_id"] in game_ids:
            by_game[row["game_id"]].append(row)
    eligible, exclusions = [], []
    coverage, bases = Counter(), Counter()
    for game in matrix:
        rows = by_game[game["game_id"]]
        if len(rows) != 2 or len({r["team_id"] for r in rows}) != 2:
            raise ValueError(
                f"Game {game['game_id']}: missing/duplicate expected Availability rows"
            )
        if game["home_team_id"] == game["away_team_id"] or {r["team_id"] for r in rows} != {
            game["home_team_id"],
            game["away_team_id"],
        }:
            raise ValueError(f"Game {game['game_id']}: wrong Availability team")
        joined = dict(game)
        excluded = False
        for side, opposite in (("home", "away"), ("away", "home")):
            row = next(r for r in rows if r["team_id"] == game[f"{side}_team_id"])
            kickoff = row["target_kickoff_at"]
            if (
                row["feature_version"] != AVAILABILITY_VERSION
                or row["opponent_team_id"] != game[f"{opposite}_team_id"]
                or row["is_home"] is not (side == "home")
                or not isinstance(kickoff, datetime)
                or kickoff.utcoffset() is None
                or kickoff != game["kickoff_at"]
            ):
                raise ValueError(f"Game {game['game_id']}/{side}: Availability join integrity")
            if not row.get("source_fingerprint") or not game.get("source_fingerprint"):
                raise ValueError("Missing source fingerprint")
            state, basis = row["coverage_status"], row["source_time_basis"]
            coverage[(game["season"], state)] += 1
            bases[(game["season"], basis)] += 1
            expected_basis = (
                "week_aligned_backfill" if game["season"] == 2025 else "source_modified"
            )
            reason = None
            if state == "missing_source":
                if basis != "missing_source":
                    raise ValueError("missing_source requires missing_source time basis")
                reason = "missing_source"
            elif state == "no_eligible_pregame_rows":
                if basis != expected_basis:
                    raise ValueError("Forbidden historical source_time_basis")
                reason = "no_eligible_pregame_rows"
            elif state != "present":
                raise ValueError(f"Unknown Availability coverage_status: {state}")
            elif basis != expected_basis:
                raise ValueError(f"Forbidden historical source_time_basis: {basis}")
            else:
                invalid = [f for f in PREDICTORS if not numeric(row.get(f))]
                if invalid:
                    reason = "nonfinite_or_nonnumeric_predictors:" + ",".join(invalid)
            if reason:
                excluded = True
                exclusions.append(
                    dict(
                        season=game["season"],
                        game_id=game["game_id"],
                        team_side=side,
                        coverage_status=state,
                        source_time_basis=basis,
                        reason=reason,
                    )
                )
            else:
                joined.update({f"{side}_{f}": row[f] for f in PREDICTORS})
                joined[f"{side}_availability_source_fingerprint"] = row["source_fingerprint"]
        if not excluded:
            eligible.append(joined)
    paired_arrays(eligible)
    reasons = defaultdict(set)
    for row in exclusions:
        reasons[(row["season"], row["reason"])].add(row["game_id"])
    summary = {
        "matrix_games_by_season": {
            str(s): sum(r["season"] == s for r in matrix) for s in cohort.seasons
        },
        "eligible_games_by_season": {
            str(s): sum(r["season"] == s for r in eligible) for s in cohort.seasons
        },
        "excluded_games_by_season": {
            str(s): len({r["game_id"] for r in exclusions if r["season"] == s})
            for s in cohort.seasons
        },
        "excluded_games_by_season_reason": [
            {"season": s, "reason": reason, "games": len(ids)}
            for (s, reason), ids in sorted(reasons.items())
        ],
        "exclusion_side_records": len(exclusions),
        "coverage_status_counts": [
            {"season": s, "coverage_status": state, "team_rows": count}
            for (s, state), count in sorted(coverage.items())
        ],
        "source_time_basis_counts": [
            {"season": s, "source_time_basis": basis, "team_rows": count}
            for (s, basis), count in sorted(bases.items())
        ],
    }
    return eligible, exclusions, summary
