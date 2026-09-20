"""Deterministic same-season chronology with a fail-fast non-final predecessor rule."""

from bisect import bisect_left
from collections import defaultdict
from datetime import timedelta

from nfl_quant.features.team_game_rest_context.definitions import VERSION, source_fingerprint, utc


def build_rows(games):
    seen = set()
    timelines = defaultdict(list)
    targets = []
    for raw in games:
        if raw["game_id"] in seen:
            raise ValueError(f"Duplicate canonical game ID: {raw['game_id']}")
        seen.add(raw["game_id"])
        if raw["season_phase"] not in {"regular", "postseason"}:
            continue
        if raw["game_status"] == "cancelled":
            continue
        if raw["kickoff_at"] is None:
            continue
        game = dict(raw, kickoff_at=utc(raw["kickoff_at"]))
        home, away = game["home_team_id"], game["away_team_id"]
        if home is None or away is None or home == away:
            continue
        for team in (home, away):
            timelines[(game["season"], team)].append(game)
        if game["game_status"] in {"final", "scheduled"}:
            targets.append(game)
    clocks = {}
    for key, history in timelines.items():
        history.sort(key=lambda g: (g["kickoff_at"], g["game_id"]))
        stamps = [g["kickoff_at"] for g in history]
        if len(set(stamps)) != len(stamps):
            raise ValueError(f"Equal kickoff/overlapping team chronology: {key}")
        clocks[key] = stamps
    result = []
    for target in sorted(targets, key=lambda g: (g["kickoff_at"], g["game_id"])):
        kickoff = target["kickoff_at"]
        for home in (True, False):
            team = target["home_team_id"] if home else target["away_team_id"]
            opponent = target["away_team_id"] if home else target["home_team_id"]
            key = (target["season"], team)
            prior = timelines[key][: bisect_left(clocks[key], kickoff)]
            previous = prior[-1] if prior else None
            if previous is not None and previous["game_status"] != "final":
                raise ValueError(
                    f"Game {target['game_id']}/team {team}: latest previous game "
                    f"{previous['game_id']} is not final ({previous['game_status']})"
                )
            played = [g for g in prior if g["game_status"] == "final"]
            prior14 = [g for g in played if kickoff - timedelta(days=14) <= g["kickoff_at"]]
            prior21 = [g for g in played if kickoff - timedelta(days=21) <= g["kickoff_at"]]
            hours = (kickoff - previous["kickoff_at"]).total_seconds() / 3600 if previous else None
            if hours is not None and hours <= 0:
                raise ValueError("Previous kickoff must be strictly before target")
            row = dict(
                game_id=target["game_id"],
                team_id=team,
                opponent_team_id=opponent,
                is_home=home,
                season=target["season"],
                target_kickoff_at=kickoff,
                feature_version=VERSION,
                previous_game_id=previous["game_id"] if previous else None,
                previous_kickoff_at=previous["kickoff_at"] if previous else None,
                rest_hours_since_previous_kickoff=hours,
                short_rest_flag=hours < 156.0 if hours is not None else None,
                extended_rest_flag=hours > 180.0 if hours is not None else None,
                games_in_prior_14_days=len(prior14),
                games_in_prior_21_days=len(prior21),
            )
            row["source_fingerprint"] = source_fingerprint(row, prior14, prior21)
            result.append(row)
    if len({(r["game_id"], r["team_id"]) for r in result}) != len(result):
        raise ValueError("Duplicate team-game targets")
    return result
