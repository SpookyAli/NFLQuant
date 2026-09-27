"""Read-only source loads, strict paired eligibility, and semantic fingerprints."""

from collections import Counter, defaultdict
from numbers import Integral, Real

import numpy as np
from sqlalchemy import bindparam, text

from nfl_quant.features.team_game_availability.definitions import VERSION as AVAILABILITY_VERSION
from nfl_quant.features.team_game_pregame_context.builder import check_semantics, utc
from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    QB_PREDICTORS,
    REST_PREDICTORS,
    TEAM_CONTEXT_PREDICTORS,
    TEAM_TRAVEL_PREDICTORS,
    UPSTREAM_FINGERPRINT_FIELDS,
)
from nfl_quant.features.team_game_qb_context.definitions import QB_CONTEXT_VERSION
from nfl_quant.features.team_game_rest_context.definitions import VERSION as REST_VERSION
from nfl_quant.features.venue_travel_context.definitions import TEAM_TRAVEL_VERSION
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.spread_home_margin.dataset import feature_array, prepare_training_rows
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    ADDED_COLUMNS,
    CONTEXT_VERSION,
    EXPERIMENT_VERSION,
    GAME_MODEL_MATRIX_VERSION,
    GAME_VENUE_COLUMNS,
    GAME_VENUE_VERSION,
    validate_feature_contract,
)

UPSTREAM_VERSIONS = {
    "qb_context_feature_version": QB_CONTEXT_VERSION,
    "availability_feature_version": AVAILABILITY_VERSION,
    "rest_context_feature_version": REST_VERSION,
    "travel_context_feature_version": TEAM_TRAVEL_VERSION,
    "game_venue_feature_version": GAME_VENUE_VERSION,
}


def _load_sql(table, order):
    return text(f"""
        SELECT c.* FROM features.{table} c
        JOIN models.game_feature_matrix m ON m.game_id = c.game_id
        WHERE m.matrix_version = :matrix_version AND m.season IN :seasons
          AND m.game_status = 'final' AND m.target_home_margin IS NOT NULL
          AND c.feature_version = :feature_version
        ORDER BY m.kickoff_at, m.game_id{order}
    """).bindparams(bindparam("seasons", expanding=True))


LOAD_PREGAME_CONTEXT_SQL = _load_sql("team_game_pregame_context", ", c.team_id")
LOAD_GAME_VENUE_SQL = _load_sql("game_venue_context", "")


def _load(connection, seasons, statement, version):
    return [
        dict(row)
        for row in connection.execute(
            statement,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(seasons),
                "feature_version": version,
            },
        ).mappings()
    ]


def load_pregame_context_rows(connection, seasons):
    return _load(connection, seasons, LOAD_PREGAME_CONTEXT_SQL, CONTEXT_VERSION)


def load_game_venue_rows(connection, seasons):
    return _load(connection, seasons, LOAD_GAME_VENUE_SQL, GAME_VENUE_VERSION)


def _numeric(value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        return False
    try:
        return bool(np.isfinite(float(value)))
    except OverflowError, ValueError:
        return False


def _count(value):
    return isinstance(value, Integral) and not isinstance(value, (bool, np.bool_)) and value >= 0


def _venue_values(row):
    if not _numeric(row.get("venue_elevation_m")):
        raise ValueError("Invalid Venue elevation")
    if not isinstance(row.get("international_venue_flag"), bool):
        raise ValueError("Invalid Venue international flag")


def _context_values(row):
    """Retain upstream semantics, with explicit type and cold-start checks."""
    for field in TEAM_CONTEXT_PREDICTORS:
        if field not in row:
            raise ValueError(f"Missing context predictor: {field}")
    for field in (*QB_PREDICTORS, *REST_PREDICTORS, *TEAM_TRAVEL_PREDICTORS):
        value = row[field]
        if field in ("short_rest_flag", "extended_rest_flag"):
            continue
        if value is not None and not _numeric(value):
            raise ValueError(f"Invalid numeric context: {field}")
    if not _count(row.get("qb1_candidate_count")):
        raise ValueError("Invalid QB candidate count")
    for field in (
        "team_qb1_changes_season_prior",
        "games_in_prior_14_days",
        "games_in_prior_21_days",
    ):
        if not _count(row[field]):
            raise ValueError(f"Invalid required count: {field}")
    cold = row["rest_hours_since_previous_kickoff"] is None
    if any((row[field] is None) != cold for field in ("short_rest_flag", "extended_rest_flag")):
        raise ValueError("Inconsistent Rest cold start")
    availability = dict(
        row,
        coverage_status=row["availability_coverage_status"],
        source_time_basis=row["availability_source_time_basis"],
    )
    for field in AVAILABILITY_PREDICTORS:
        value = row[field]
        if value is not None and (not _numeric(value) or value < 0):
            raise ValueError(f"Invalid Availability predictor: {field}")
    # Source semantics (including integer Availability counts) remain authoritative.
    check_semantics(row, availability, row, row)


def _identity(row, game, version):
    if (
        row.get("game_id") != game["game_id"]
        or row.get("feature_version") != version
        or row.get("season") != game["season"]
        or utc(row.get("target_kickoff_at")) != utc(game["kickoff_at"])
    ):
        raise ValueError("Context identity/version mismatch")
    if not isinstance(row.get("source_fingerprint"), str) or not row["source_fingerprint"]:
        raise ValueError("Missing source fingerprint")


def _availability_reason(row, season):
    state, basis = row["availability_coverage_status"], row["availability_source_time_basis"]
    expected = "week_aligned_backfill" if season == 2025 else "source_modified"
    if state == "missing_source" and basis == "missing_source":
        return state
    if state in ("present", "no_eligible_pregame_rows") and basis == expected:
        return None if state == "present" else state
    raise ValueError("Invalid historical Availability state/time basis")


def paired_arrays(rows):
    validate_feature_contract()
    control = feature_array(rows)
    added = np.empty((len(rows), len(ADDED_COLUMNS)), dtype=float)
    for i, row in enumerate(rows):
        _venue_values(row)
        for side in ("home", "away"):
            context = {
                key.removeprefix(f"{side}_"): value
                for key, value in row.items()
                if key.startswith(f"{side}_")
            }
            _context_values(context)
            if _availability_reason(context, row["season"]) is not None:
                raise ValueError("Excluded Availability block cannot enter paired arrays")
        for j, field in enumerate(ADDED_COLUMNS):
            added[i, j] = np.nan if row[field] is None else row[field]
    return control, np.column_stack((control, added))


def prepare_cohort(matrix_rows, context_rows, venue_rows, cohort):
    validate_feature_contract()
    matrix = prepare_training_rows(matrix_rows, cohort.seasons)
    contexts, venues = defaultdict(list), defaultdict(list)
    for row in context_rows:
        contexts[row["game_id"]].append(row)
    for row in venue_rows:
        venues[row["game_id"]].append(row)
    eligible, exclusions, candidates = [], [], []
    distributions = {
        field: Counter()
        for field in (
            "qb1_resolution_status",
            "availability_coverage_status",
            "availability_source_time_basis",
        )
    }
    for game in matrix:
        game_id = game["game_id"]
        if not game.get("source_fingerprint"):
            raise ValueError("Missing Matrix source fingerprint")
        if (
            game["home_team_id"] is None
            or game["away_team_id"] is None
            or game["home_team_id"] == game["away_team_id"]
        ):
            raise ValueError("Invalid Matrix teams")
        if len(venues[game_id]) != 1:
            raise ValueError("Missing/duplicate Game Venue row")
        venue = venues[game_id][0]
        _identity(venue, game, GAME_VENUE_VERSION)
        _venue_values(venue)
        rows = contexts[game_id]
        if len(rows) != 2 or {r["team_id"] for r in rows} != {
            game["home_team_id"],
            game["away_team_id"],
        }:
            raise ValueError("Missing/duplicate/wrong team context rows")
        joined = dict(game)
        joined.update({f: venue[f] for f in GAME_VENUE_COLUMNS})
        joined["game_venue_source_fingerprint"] = venue["source_fingerprint"]
        excluded = False
        for side, opposite in (("home", "away"), ("away", "home")):
            row = next(r for r in rows if r["team_id"] == game[f"{side}_team_id"])
            _identity(row, game, CONTEXT_VERSION)
            if row.get("opponent_team_id") != game[f"{opposite}_team_id"] or row.get(
                "is_home"
            ) is not (side == "home"):
                raise ValueError("Team context opponent/orientation mismatch")
            if any(row.get(f) != version for f, version in UPSTREAM_VERSIONS.items()):
                raise ValueError("Wrong integrated upstream version")
            if any(
                not isinstance(row.get(f), str) or not row[f] for f in UPSTREAM_FINGERPRINT_FIELDS
            ):
                raise ValueError("Missing upstream source fingerprint")
            if (
                venue.get("venue_id") is None
                or row.get("target_venue_id") != venue["venue_id"]
                or row.get("game_venue_source_fingerprint") != venue["source_fingerprint"]
            ):
                raise ValueError("Game Venue target/lineage mismatch")
            _context_values(row)
            reason = _availability_reason(row, game["season"])
            for field, counter in distributions.items():
                counter[(game["season"], row[field])] += 1
            joined.update({f"{side}_{f}": row[f] for f in TEAM_CONTEXT_PREDICTORS})
            for field in (
                "qb1_resolution_status",
                "qb1_candidate_count",
                "qb1_player_id",
                "availability_coverage_status",
                "availability_source_time_basis",
                "anchor_venue_id",
                "target_venue_id",
            ):
                joined[f"{side}_{field}"] = row[field]
            joined[f"{side}_context_source_fingerprint"] = row["source_fingerprint"]
            if reason:
                excluded = True
                exclusions.append(
                    dict(
                        season=game["season"],
                        game_id=game_id,
                        team_side=side,
                        coverage_status=row["availability_coverage_status"],
                        source_time_basis=row["availability_source_time_basis"],
                        reason=reason,
                    )
                )
        candidates.append(joined)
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
            dict(season=s, reason=reason, games=len(ids))
            for (s, reason), ids in sorted(reasons.items())
        ],
        "exclusion_side_records": len(exclusions),
        "candidate_distributions": {
            field: [
                dict(season=s, value=value, team_rows=count)
                for (s, value), count in sorted(counter.items())
            ]
            for field, counter in distributions.items()
        },
        "context_null_counts": {
            population: {
                str(s): {
                    f: sum(r[f] is None for r in rows if r["season"] == s) for f in ADDED_COLUMNS
                }
                for s in cohort.seasons
            }
            for population, rows in (("candidate", candidates), ("eligible", eligible))
        },
    }
    return eligible, exclusions, summary


def _fingerprint_scalar(value):
    """Preserve semantic values while making NumPy scalars canonical-JSON safe."""
    return value.item() if isinstance(value, np.generic) else value


def experiment_fingerprint(rows, cohort):
    ordered = sorted(rows, key=lambda r: (utc(r["kickoff_at"]), r["game_id"]))
    return build_source_record_hash(
        {
            "experiment_version": EXPERIMENT_VERSION,
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "context_version": CONTEXT_VERSION,
            "game_venue_version": GAME_VENUE_VERSION,
            "cohort": cohort.name,
            "temporal_standard": cohort.temporal_standard,
            "temporal_limitations": cohort.temporal_limitations,
            "eligible_games": [
                [
                    _fingerprint_scalar(r["game_id"]),
                    r["source_fingerprint"],
                    r["game_venue_source_fingerprint"],
                    r["home_context_source_fingerprint"],
                    r["away_context_source_fingerprint"],
                    [_fingerprint_scalar(r[f]) for f in ADDED_COLUMNS],
                    _fingerprint_scalar(r["target_home_margin"]),
                ]
                for r in ordered
            ],
        }
    )
