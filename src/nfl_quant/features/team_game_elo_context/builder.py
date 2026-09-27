"""Pure replay of canonical game/result mappings; no persistence dependencies."""

from collections.abc import Mapping
from itertools import groupby
from math import isfinite
from numbers import Integral, Real

from nfl_quant.features.team_game_elo_context.definitions import (
    ELO_SCALE,
    GAME_FIELDS,
    HOME_FIELD_ADVANTAGE,
    INITIAL_RATING,
    K_FACTOR,
    REPLAY_START_SEASON,
    RESULT_FIELDS,
    SEASON_CARRYOVER,
    VERSION,
)
from nfl_quant.features.team_game_elo_context.fingerprint import (
    extend_history,
    initial_history_hash,
    source_fingerprint,
    transition_fingerprint,
    utc,
)


def _integer(value, field, minimum=0):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < minimum:
        raise ValueError(f"{field} must be an integer >= {minimum}")
    return int(value)


def expected_home_result(home_rating, away_rating, neutral_site):
    """Frozen base-10 expectation; HFA never changes stored team state."""
    for rating in (home_rating, away_rating):
        if isinstance(rating, bool) or not isinstance(rating, Real) or not isfinite(rating):
            raise ValueError("Ratings must be finite real numbers")
    if not isinstance(neutral_site, bool):
        raise ValueError("neutral_site must be boolean")
    effective_home = float(home_rating) + (0.0 if neutral_site else HOME_FIELD_ADVANTAGE)
    exponent = (float(away_rating) - effective_home) / ELO_SCALE
    # Equivalent logistic form avoids overflowing 10**exponent.
    if exponent > 0:
        inverse = 10 ** (-exponent)
        return inverse / (1 + inverse)
    return 1 / (1 + 10**exponent)


def _eligible_games(games):
    seen, eligible = set(), []
    for raw in games:
        if not isinstance(raw, Mapping):
            raise ValueError("Each game must be a canonical mapping")
        missing = set(GAME_FIELDS) - raw.keys()
        if missing:
            raise ValueError(f"Missing canonical fields: {sorted(missing)}")
        game = {field: raw[field] for field in GAME_FIELDS}
        for field in ("game_id", "home_team_id", "away_team_id"):
            game[field] = _integer(game[field], field, 1)
        if game["game_id"] in seen:
            raise ValueError("Duplicate canonical game_id")
        seen.add(game["game_id"])
        game["season"] = _integer(game["season"], "season", REPLAY_START_SEASON)
        if game["week"] is not None:
            game["week"] = _integer(game["week"], "week")
        game["kickoff_at"] = utc(game["kickoff_at"])
        if game["home_team_id"] == game["away_team_id"]:
            raise ValueError("Home and away teams must be distinct")
        if not isinstance(game["neutral_site"], bool):
            raise ValueError("neutral_site must be boolean")
        if game["season_phase"] not in ("regular", "postseason", "preseason"):
            raise ValueError("Unknown season_phase")
        if game["game_status"] not in (
            "final",
            "scheduled",
            "in_progress",
            "postponed",
            "cancelled",
        ):
            raise ValueError("Unknown game_status")
        if game["game_status"] != "final" or game["season_phase"] == "preseason":
            continue
        for field in RESULT_FIELDS:
            game[field] = _integer(raw.get(field), field)
        eligible.append(game)
    eligible.sort(key=lambda g: (g["season"], g["kickoff_at"], g["game_id"]))
    for previous, current in zip(eligible, eligible[1:], strict=False):
        if previous["season"] != current["season"] and (
            previous["kickoff_at"] >= current["kickoff_at"]
        ):
            raise ValueError("Overlapping season chronology")
    return eligible


def build_rows(games, *, covered_seasons, seasons=None):
    """Replay canonical mappings with explicit caller-verified history coverage.

    covered_seasons attests which seasons were intentionally loaded/verified,
    including empty seasons. It is never inferred from games. Coverage must be
    contiguous from 2018 through every supplied or requested season. The caller
    remains responsible for truthfully supplying complete history for all teams.
    Optional seasons filter outputs only. Coverage does not enter fingerprints.
    """
    coverage_values = [
        _integer(season, "covered season", REPLAY_START_SEASON) for season in covered_seasons
    ]
    coverage = set(coverage_values)
    if len(coverage) != len(coverage_values):
        raise ValueError("Duplicate covered seasons")
    if coverage and coverage != set(range(REPLAY_START_SEASON, max(coverage) + 1)):
        raise ValueError("Coverage must be contiguous from 2018")
    selected = (
        None
        if seasons is None
        else {_integer(season, "requested season", REPLAY_START_SEASON) for season in seasons}
    )
    games = list(games)
    eligible = _eligible_games(games)
    # Include non-final/preseason rows in coverage validation, not just targets.
    required_max = max(
        [REPLAY_START_SEASON - 1, *(g["season"] for g in games), *(selected or ())],
    )
    if not set(range(REPLAY_START_SEASON, required_max + 1)).issubset(coverage):
        raise ValueError(
            "Coverage must include every season from 2018 through input/requested seasons"
        )
    ratings, lifetime, season_counts = {}, {}, {}
    history = initial_history_hash()
    current_season = REPLAY_START_SEASON
    rows = []
    for (season, _kickoff), batch_iter in groupby(
        eligible, key=lambda g: (g["season"], g["kickoff_at"])
    ):
        batch = list(batch_iter)
        while current_season < season:
            current_season += 1
            ratings = {
                team: INITIAL_RATING + SEASON_CARRYOVER * (rating - INITIAL_RATING)
                for team, rating in ratings.items()
            }
            season_counts = {}
            history = transition_fingerprint(history, current_season)
        teams = [g[field] for g in batch for field in ("home_team_id", "away_team_id")]
        if len(set(teams)) != len(teams):
            raise ValueError("Team appears multiple times at equal kickoff")
        for team in teams:
            ratings.setdefault(team, INITIAL_RATING)
        # Capture the entire batch before updating ratings, counters, or hashes.
        for game in batch:
            for is_home in (True, False):
                team = game["home_team_id"] if is_home else game["away_team_id"]
                opponent = game["away_team_id"] if is_home else game["home_team_id"]
                row = dict(
                    game_id=game["game_id"],
                    team_id=team,
                    opponent_team_id=opponent,
                    season=season,
                    season_phase=game["season_phase"],
                    week=game["week"],
                    target_kickoff_at=game["kickoff_at"],
                    is_home=is_home,
                    neutral_site=game["neutral_site"],
                    feature_version=VERSION,
                    pregame_elo_rating=ratings[team],
                    games_prior=lifetime.get(team, 0),
                    season_games_prior=season_counts.get(team, 0),
                )
                row["source_fingerprint"] = source_fingerprint(row, history)
                if selected is None or season in selected:
                    rows.append(row)
        for game in batch:
            home, away = game["home_team_id"], game["away_team_id"]
            actual = (
                1.0
                if game["home_score"] > game["away_score"]
                else 0.5
                if game["home_score"] == game["away_score"]
                else 0.0
            )
            delta = K_FACTOR * (
                actual - expected_home_result(ratings[home], ratings[away], game["neutral_site"])
            )
            ratings[home] += delta
            ratings[away] -= delta
            for team in (home, away):
                if not isfinite(ratings[team]):
                    raise ValueError("Non-finite Elo state")
                lifetime[team] = lifetime.get(team, 0) + 1
                season_counts[team] = season_counts.get(team, 0) + 1
            history = extend_history(history, game)
    return rows
