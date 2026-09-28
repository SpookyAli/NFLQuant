"""Read-only source loading and strict paired Matrix V1 / Elo joins."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from numbers import Integral, Real

import numpy as np
from sqlalchemy import bindparam, text

from nfl_quant.features.team_game_elo_context.definitions import INITIAL_RATING
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.definitions import GAME_MODEL_MATRIX_VERSION
from nfl_quant.models.spread_home_margin.dataset import feature_array, prepare_training_rows
from nfl_quant.models.spread_home_margin.dataset import load_training_rows as load_training_rows
from nfl_quant.models.spread_home_margin.definitions import SPREAD_TARGET
from nfl_quant.models.spread_home_margin_elo_context_ablation.definitions import (
    CONTROL_COLUMNS,
    ELO_CONTEXT_COLUMNS,
    ELO_CONTEXT_VERSION,
    EXPERIMENT_VERSION,
    TREATMENT_COLUMNS,
    validate_feature_contract,
)

LOAD_ELO_CONTEXT_SQL = text("""
    SELECT e.*
    FROM features.team_game_elo_context AS e
    JOIN models.game_feature_matrix AS m ON m.game_id = e.game_id
    WHERE m.matrix_version = :matrix_version
      AND m.season IN :seasons
      AND m.game_status = 'final'
      AND m.target_home_margin IS NOT NULL
      AND e.feature_version = :elo_context_version
    ORDER BY e.game_id, e.team_id
""").bindparams(bindparam("seasons", expanding=True))


def load_elo_context_rows(connection, seasons):
    """Load stored Elo once, restricted to the labeled matrix population."""
    return [
        dict(row)
        for row in connection.execute(
            LOAD_ELO_CONTEXT_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(seasons),
                "elo_context_version": ELO_CONTEXT_VERSION,
            },
        ).mappings()
    ]


def _rating(value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError("pregame_elo_rating must be a finite numeric Real")
    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError("Invalid pregame_elo_rating") from exc
    if not np.isfinite(result):
        raise ValueError("pregame_elo_rating must be finite")
    return result


def _instant(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("kickoff must be timezone-aware")
    return value.astimezone(UTC)


def _fingerprint(row):
    value = row.get("source_fingerprint")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing source_fingerprint")
    return value


def _validate_elo(row, game, side, opponent):
    if row.get("feature_version") != ELO_CONTEXT_VERSION:
        raise ValueError("Unexpected Elo feature_version")
    if not isinstance(row.get("is_home"), (bool, np.bool_)) or bool(row["is_home"]) != (
        side == "home"
    ):
        raise ValueError("Wrong Elo is_home orientation")
    if row.get("opponent_team_id") != opponent:
        raise ValueError("Wrong Elo opponent_team_id")
    for field in ("season", "season_phase", "week"):
        if field not in row or field not in game or row[field] != game[field]:
            raise ValueError(f"Elo {field} mismatch")
    if _instant(row.get("target_kickoff_at")) != _instant(game["kickoff_at"]):
        raise ValueError("Elo kickoff mismatch")
    if not isinstance(row.get("neutral_site"), (bool, np.bool_)):
        raise ValueError("Elo neutral_site must be boolean")
    _fingerprint(row)
    rating = _rating(row.get("pregame_elo_rating"))
    for field in ("games_prior", "season_games_prior"):
        value = row.get(field)
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, Integral) or value < 0:
            raise ValueError(f"Invalid Elo {field}")
    if row["season_games_prior"] > row["games_prior"]:
        raise ValueError("season_games_prior exceeds games_prior")
    cold_start = row["games_prior"] == 0
    if cold_start and (rating != INITIAL_RATING or row["season_games_prior"] != 0):
        raise ValueError("Invalid Elo cold start")
    return rating, bool(cold_start)


def prepare_cohort(matrix_rows, elo_rows, cohort):
    """Preserve every eligible game, failing rather than excluding missing Elo."""
    validate_feature_contract()
    matrix = prepare_training_rows(matrix_rows, cohort.seasons)
    counts = Counter(row["season"] for row in matrix)
    if any(not counts[season] for season in cohort.seasons):
        raise ValueError("Every requested season must contain labeled games")
    game_ids = {row["game_id"] for row in matrix}
    by_game = defaultdict(list)
    for row in elo_rows:
        # Inputs may span seasons outside this cohort; only selected games participate.
        if row["game_id"] in game_ids:
            by_game[row["game_id"]].append(row)
    joined_rows = []
    cold_starts = 0
    for game in matrix:
        if game.get("season_phase") not in ("regular", "postseason"):
            raise ValueError("Matrix game must be regular/postseason")
        _fingerprint(game)
        home, away = game["home_team_id"], game["away_team_id"]
        if home is None or away is None or home == away:
            raise ValueError("Matrix teams must be distinct and non-null")
        team_rows = by_game[game["game_id"]]
        if len(team_rows) != 2:
            raise ValueError("Expected exactly two Elo rows per matrix game")
        teams = [row.get("team_id") for row in team_rows]
        if len(set(teams)) != 2 or set(teams) != {home, away}:
            raise ValueError("Duplicate or wrong Elo team")
        by_team = {row["team_id"]: row for row in team_rows}
        joined = dict(game)
        for side, team, opponent in (("home", home, away), ("away", away, home)):
            row = by_team[team]
            rating, cold_start = _validate_elo(row, game, side, opponent)
            cold_starts += int(cold_start)
            joined[f"{side}_pregame_elo_rating"] = rating
            joined[f"{side}_elo_source_fingerprint"] = row["source_fingerprint"]
        if by_team[home]["neutral_site"] != by_team[away]["neutral_site"]:
            raise ValueError("Elo neutral_site disagreement")
        joined_rows.append(joined)
    summary = {
        "matrix_games": len(matrix),
        "joined_games": len(joined_rows),
        "elo_team_rows": 2 * len(joined_rows),
        "cold_start_team_rows": cold_starts,
        "matrix_games_by_season": {str(s): counts[s] for s in cohort.seasons},
        "joined_games_by_season": {
            str(s): sum(row["season"] == s for row in joined_rows) for s in cohort.seasons
        },
    }
    return joined_rows, summary


def paired_arrays(rows):
    """Append raw unadjusted ratings to the one shared baseline feature array."""
    validate_feature_contract()
    control = feature_array(rows)
    extra = np.empty((len(rows), len(ELO_CONTEXT_COLUMNS)), dtype=np.float64)
    for index, row in enumerate(rows):
        for column_index, column in enumerate(ELO_CONTEXT_COLUMNS):
            extra[index, column_index] = _rating(row.get(column))
    return control, np.column_stack((control, extra))


def experiment_fingerprint(rows, requested_seasons):
    """Bind exact semantic inputs and frozen contracts, excluding persistence clocks."""
    ordered = sorted(rows, key=lambda row: (_instant(row["kickoff_at"]), row["game_id"]))
    return build_source_record_hash(
        {
            "experiment_version": EXPERIMENT_VERSION,
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "elo_context_version": ELO_CONTEXT_VERSION,
            "control_feature_columns": CONTROL_COLUMNS,
            "treatment_feature_columns": TREATMENT_COLUMNS,
            "requested_seasons": tuple(requested_seasons),
            "target_name": SPREAD_TARGET,
            "eligible_games": [
                [
                    row["game_id"],
                    row["source_fingerprint"],
                    row["home_elo_source_fingerprint"],
                    row["away_elo_source_fingerprint"],
                    _rating(row["home_pregame_elo_rating"]),
                    _rating(row["away_pregame_elo_rating"]),
                    float(row[SPREAD_TARGET]),
                ]
                for row in ordered
            ],
        }
    )
