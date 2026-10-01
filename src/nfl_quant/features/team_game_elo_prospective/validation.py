"""Independent Elo replay and semantic validation; never invokes the builder."""

from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from math import isclose, isfinite
from numbers import Integral, Real

from sqlalchemy import text

from nfl_quant.features.team_game_elo_prospective import repository
from nfl_quant.features.team_game_elo_prospective.definitions import (
    ELO_SCALE,
    FIELDS,
    GAME_FIELDS,
    HISTORICAL_ELO_VERSION,
    HOME_FIELD_ADVANTAGE,
    INITIAL_RATING,
    K_FACTOR,
    KEY,
    REPLAY_START_SEASON,
    SEASON_CARRYOVER,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash

# Diagnostic comparison only: never round state or fingerprint payloads.
RATING_REL_TOL = 1e-12
RATING_ABS_TOL = 1e-9


def _int(value, label, minimum=0):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < minimum:
        raise ValueError(f"{label}: expected integer >= {minimum}")
    return int(value)


def _time(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("kickoff must be timezone-aware")
    return value.astimezone(UTC)


def _seasons(values, label, *, allow_empty=False):
    result = [_int(v, label, REPLAY_START_SEASON) for v in values]
    if not result and not allow_empty:
        raise ValueError(f"{label}: empty")
    return result


def _reconstruct(games, coverage, requested):
    """Independent chronology scan with explicit timestamp groups and hash evidence."""
    covered = _seasons(coverage, "coverage", allow_empty=True)
    if len(set(covered)) != len(covered):
        raise ValueError("duplicate coverage")
    if covered and set(covered) != set(range(REPLAY_START_SEASON, max(covered) + 1)):
        raise ValueError("coverage must be contiguous from 2018")
    requested = set(_seasons(requested, "requested seasons"))
    known_ids, source, all_seasons = set(), [], set(requested)
    for raw in games:
        if not isinstance(raw, Mapping) or any(k not in raw for k in GAME_FIELDS):
            raise ValueError("missing canonical game fields")
        g = {field: raw[field] for field in GAME_FIELDS}
        for field in ("game_id", "home_team_id", "away_team_id"):
            g[field] = _int(g[field], field, 1)
        if g["game_id"] in known_ids:
            raise ValueError("duplicate game ID")
        known_ids.add(g["game_id"])
        g["season"] = _int(g["season"], "season", REPLAY_START_SEASON)
        all_seasons.add(g["season"])
        g["kickoff_at"] = _time(g["kickoff_at"])
        if g["week"] is not None:
            g["week"] = _int(g["week"], "week")
        if g["home_team_id"] == g["away_team_id"]:
            raise ValueError("teams must be distinct")
        if type(g["neutral_site"]) is not bool:
            raise ValueError("neutral_site must be boolean")
        if g["season_phase"] not in ("regular", "postseason", "preseason"):
            raise ValueError("invalid phase")
        if g["game_status"] not in ("final", "scheduled", "in_progress", "postponed", "cancelled"):
            raise ValueError("invalid status")
        if g["game_status"] == "final" and g["season_phase"] != "preseason":
            for field in ("home_score", "away_score"):
                g[field] = _int(raw.get(field), field)
        if g["game_status"] in ("final", "scheduled") and g["season_phase"] != "preseason":
            source.append(g)
    if not set(range(REPLAY_START_SEASON, max(all_seasons) + 1)) <= set(covered):
        raise ValueError("coverage does not include all supplied/requested seasons from 2018")
    source.sort(key=lambda g: (g["season"], g["kickoff_at"], g["game_id"]))
    contract = {
        "feature_version": VERSION,
        "historical_elo_version": HISTORICAL_ELO_VERSION,
        "initial_rating": INITIAL_RATING,
        "elo_scale": ELO_SCALE,
        "k_factor": K_FACTOR,
        "home_field_advantage": HOME_FIELD_ADVANTAGE,
        "season_carryover": SEASON_CARRYOVER,
        "replay_start_season": REPLAY_START_SEASON,
        "season_policy": "canonical_season_order_with_strict_kickoff_compatibility",
        "history_cutoff_policy": "strict_prior_final_kickoff",
        "scheduled_update_policy": "never_update",
        "same_kickoff_policy": "combined_participant_integrity_then_capture_before_final_updates",
        "annual_transition_policy": "every_known_team_every_annual_transition",
    }
    digest = build_source_record_hash(contract)
    state = {}  # team -> [rating, lifetime count, season count]
    year, position, previous_time = REPLAY_START_SEASON, 0, None
    expected = []
    while position < len(source):
        first = source[position]
        season, kickoff = first["season"], first["kickoff_at"]
        if previous_time is not None and kickoff <= previous_time:
            raise ValueError("overlapping season chronology")
        stop = position + 1
        while stop < len(source) and (source[stop]["season"], source[stop]["kickoff_at"]) == (
            season,
            kickoff,
        ):
            stop += 1
        batch = source[position:stop]
        while year < season:
            year += 1
            for values in state.values():
                values[0] = INITIAL_RATING + SEASON_CARRYOVER * (values[0] - INITIAL_RATING)
                values[2] = 0
            digest = build_source_record_hash({"prior": digest, "entering_season": year})
        participants = []
        for g in batch:
            participants.extend((g["home_team_id"], g["away_team_id"]))
        if len(set(participants)) != len(participants):
            raise ValueError("duplicate team at same kickoff")
        for team in participants:
            state.setdefault(team, [INITIAL_RATING, 0, 0])
        for g in batch:
            if g["game_status"] != "scheduled":
                continue
            home, away = g["home_team_id"], g["away_team_id"]
            for team, opponent, is_home in ((home, away, True), (away, home, False)):
                rating, lifetime, in_season = state[team]
                row = dict(
                    game_id=g["game_id"],
                    team_id=team,
                    opponent_team_id=opponent,
                    season=season,
                    season_phase=g["season_phase"],
                    week=g["week"],
                    target_kickoff_at=kickoff,
                    is_home=is_home,
                    neutral_site=g["neutral_site"],
                    feature_version=VERSION,
                    pregame_elo_rating=rating,
                    games_prior=lifetime,
                    season_games_prior=in_season,
                )
                row["source_fingerprint"] = build_source_record_hash(
                    {
                        "contract": contract,
                        "prior_history": digest,
                        "target": {field: g[field] for field in GAME_FIELDS},
                        "row": dict(row),
                    }
                )
                if season in requested:
                    expected.append(row)
        for g in batch:
            if g["game_status"] != "final":
                continue
            home, away = state[g["home_team_id"]], state[g["away_team_id"]]
            effective = home[0] + (0.0 if g["neutral_site"] else HOME_FIELD_ADVANTAGE)
            exponent = (away[0] - effective) / ELO_SCALE
            # Stable base-10 logistic; equivalent branches preserve exact float payloads.
            power = 10.0 ** (-abs(exponent))
            probability = power / (1.0 + power) if exponent > 0 else 1.0 / (1.0 + power)
            outcome = 0.5
            if g["home_score"] != g["away_score"]:
                outcome = float(g["home_score"] > g["away_score"])
            change = K_FACTOR * (outcome - probability)
            home[0], away[0] = home[0] + change, away[0] - change
            for values in (home, away):
                if not isfinite(values[0]):
                    raise ValueError("non-finite reconstructed rating")
                values[1] += 1
                values[2] += 1
            digest = build_source_record_hash({"prior": digest, "game": g})
        position, previous_time = stop, kickoff
    return expected


def persistence_snapshot(rows):
    """Record exact key/fingerprint/clocks for a later no-op check."""
    snapshot = {}
    for row in rows:
        key = tuple(row[k] for k in KEY)
        if key in snapshot:
            raise ValueError("duplicate snapshot key")
        snapshot[key] = {k: row[k] for k in ("source_fingerprint", "created_at", "updated_at")}
    return snapshot


def validate_rows(games, rows, *, covered_seasons, seasons, baseline=None):
    """JSON-safe report; malformed sources are violations, not silently skipped games."""
    games, rows = list(games), list(rows)
    coverage, requested = [], []
    violations = []
    expected = []
    try:
        coverage, requested = list(covered_seasons), list(seasons)
        expected = _reconstruct(games, coverage, requested)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        violations.append(f"source integrity: {error}")
    actual_keys = set()
    expected_map = {tuple(r[k] for k in KEY): r for r in expected}
    clock_violations = 0
    for index, raw in enumerate(rows):
        try:
            if not isinstance(raw, Mapping) or any(k not in raw for k in FIELDS):
                raise ValueError("missing row fields")
            row = {k: raw[k] for k in FIELDS}
            for field in ("game_id", "team_id", "opponent_team_id"):
                row[field] = _int(row[field], field, 1)
            for field in ("season", "games_prior", "season_games_prior"):
                row[field] = _int(row[field], field)
            if row["week"] is not None:
                row["week"] = _int(row["week"], "week")
            for field in ("is_home", "neutral_site"):
                if type(row[field]) is not bool:
                    raise ValueError(f"{field} must be boolean")
            if row["feature_version"] != VERSION:
                raise ValueError("wrong feature_version")
            if row["season_games_prior"] > row["games_prior"]:
                raise ValueError("season count exceeds lifetime count")
            row["target_kickoff_at"] = _time(row["target_kickoff_at"])
            rating = row["pregame_elo_rating"]
            if isinstance(rating, bool) or not isinstance(rating, Real) or not isfinite(rating):
                raise ValueError("rating must be finite")
            key = tuple(row[k] for k in KEY)
            if key in actual_keys:
                violations.append(f"duplicate row key: {key}")
            actual_keys.add(key)
            correct = expected_map.get(key)
            if correct is None:
                violations.append(f"unexpected row key: {key}")
            else:
                for field in FIELDS:
                    matches = (
                        isclose(
                            rating, correct[field], rel_tol=RATING_REL_TOL, abs_tol=RATING_ABS_TOL
                        )
                        if field == "pregame_elo_rating"
                        else row[field] == correct[field]
                    )
                    if not matches:
                        violations.append(f"{key}: mismatch {field}")
            old = baseline.get(key) if baseline is not None else None
            if old is not None and old["source_fingerprint"] == row["source_fingerprint"]:
                for clock in ("created_at", "updated_at"):
                    if clock not in raw or raw[clock] != old[clock]:
                        violations.append(f"{key}: unchanged fingerprint but changed {clock}")
                        clock_violations += 1
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            violations.append(f"row {index}: {error}")
    for key in sorted(expected_map.keys() - actual_keys):
        violations.append(f"missing row key: {key}")
    # Summaries describe independently expected population, never malformed actual values.
    ratings = [r["pregame_elo_rating"] for r in expected]
    return {
        "feature_version": VERSION,
        "requested_seasons": sorted({int(s) for s in requested if isinstance(s, Integral)}),
        "covered_seasons": sorted({int(s) for s in coverage if isinstance(s, Integral)}),
        "eligible_games": len(expected) // 2,
        "expected_team_rows": len(expected),
        "actual_team_rows": len(rows),
        "cold_start_rows": sum(r["games_prior"] == 0 for r in expected),
        "rows_by_season": dict(sorted(Counter(str(r["season"]) for r in expected).items())),
        "rating_min": min(ratings, default=None),
        "rating_max": max(ratings, default=None),
        "games_prior_max": max((r["games_prior"] for r in expected), default=0),
        "season_games_prior_max": max((r["season_games_prior"] for r in expected), default=0),
        "violation_count": len(violations),
        "violations": violations,
        "idempotence_baseline_checked": baseline is not None,
        "persistence_clock_violations": clock_violations,
    }


def validate_elo_prospective(engine, seasons, *, baseline=None):
    requested = repository.normalize_seasons(seasons)
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            replay = repository.load_replay_inputs(connection, requested)
            stored = repository.load_stored(connection, requested)
    return validate_rows(
        replay.games,
        stored,
        covered_seasons=replay.covered_seasons,
        seasons=requested,
        baseline=baseline,
    )
