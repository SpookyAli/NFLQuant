"""Independent scan-based chronology validation; never calls the production builder."""

from collections import Counter
from datetime import timedelta
from math import isfinite
from statistics import median

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.features.team_game_rest_context.definitions import (
    FIELDS,
    KEY,
    VERSION,
    source_fingerprint,
    utc,
)
from nfl_quant.features.team_game_rest_context.repository import load_games, load_stored


def snapshot(rows):
    return {
        ":".join(str(r[k]) for k in KEY): {
            "source_fingerprint": r["source_fingerprint"],
            "created_at": utc(r["created_at"]).isoformat() if r.get("created_at") else None,
            "updated_at": utc(r["updated_at"]).isoformat() if r.get("updated_at") else None,
        }
        for r in rows
    }


def validate_rows(games, rows, *, baseline=None):
    violations = []

    def check(ok, message):
        if not ok:
            violations.append(message)

    check(len({g["game_id"] for g in games}) == len(games), "Duplicate canonical game IDs")
    history = []
    for original in games:
        if original["season_phase"] not in ("regular", "postseason"):
            continue
        if original["game_status"] == "cancelled" or original["kickoff_at"] is None:
            continue
        try:
            game = dict(original, kickoff_at=utc(original["kickoff_at"]))
        except ValueError as exc:
            violations.append(f"temporal: game {original['game_id']}: {exc}")
            continue
        if game["home_team_id"] is None or game["away_team_id"] is None:
            continue
        if game["home_team_id"] == game["away_team_id"]:
            continue
        history.append(game)
    occupied = set()
    for g in history:
        for team in (g["home_team_id"], g["away_team_id"]):
            slot = (g["season"], team, g["kickoff_at"])
            check(slot not in occupied, f"temporal: equal kickoff for season/team {slot[:2]}")
            occupied.add(slot)
    targets = [g for g in history if g["game_status"] in ("final", "scheduled")]
    expected = {}
    for target in targets:
        for home, team, opponent in (
            (True, target["home_team_id"], target["away_team_id"]),
            (False, target["away_team_id"], target["home_team_id"]),
        ):
            stamp = target["kickoff_at"]
            previous_candidates = [
                g
                for g in history
                if g["season"] == target["season"]
                and team in (g["home_team_id"], g["away_team_id"])
                and g["kickoff_at"] < stamp
            ]
            latest = max(
                previous_candidates, key=lambda g: (g["kickoff_at"], g["game_id"]), default=None
            )
            if latest is not None:
                check(
                    latest["game_status"] == "final",
                    f"temporal: game {target['game_id']}/{team}: latest prior game is not final",
                )
            windows = {}
            for days in (14, 21):
                windows[days] = [
                    g
                    for g in previous_candidates
                    if g["game_status"] == "final"
                    and stamp - timedelta(days=days) <= g["kickoff_at"] < stamp
                ]
            hours = (
                None if latest is None else (stamp - latest["kickoff_at"]).total_seconds() / 3600
            )
            row = {
                "game_id": target["game_id"],
                "team_id": team,
                "opponent_team_id": opponent,
                "is_home": home,
                "season": target["season"],
                "target_kickoff_at": stamp,
                "feature_version": VERSION,
                "previous_game_id": latest["game_id"] if latest else None,
                "previous_kickoff_at": latest["kickoff_at"] if latest else None,
                "rest_hours_since_previous_kickoff": hours,
                "short_rest_flag": None if hours is None else hours < 156.0,
                "extended_rest_flag": None if hours is None else hours > 180.0,
                "games_in_prior_14_days": len(windows[14]),
                "games_in_prior_21_days": len(windows[21]),
            }
            row["source_fingerprint"] = source_fingerprint(row, windows[14], windows[21])
            expected[tuple(row[k] for k in KEY)] = row
    actual_keys = [tuple(r[k] for k in KEY) for r in rows]
    check(len(actual_keys) == len(set(actual_keys)), "Duplicate stored Rest Context keys")
    check(set(actual_keys) == set(expected), "Target population/version mismatch")
    for game in targets:
        check(
            sum(r["game_id"] == game["game_id"] for r in rows) == 2,
            f"Game {game['game_id']}: expected exactly two team rows",
        )
    for row in rows:
        key = tuple(row[k] for k in KEY)
        reference = expected.get(key)
        if reference is None:
            continue
        for field in FIELDS:
            prefix = "fingerprint" if field == "source_fingerprint" else "row"
            check(row.get(field) == reference[field], f"{prefix}: {key}: wrong {field}")
        if row.get("previous_kickoff_at") is not None:
            try:
                check(
                    utc(row["previous_kickoff_at"]) < utc(row["target_kickoff_at"]),
                    f"temporal: {key}: previous kickoff is not strictly earlier",
                )
            except ValueError as exc:
                violations.append(f"temporal: {key}: {exc}")
        if row.get("previous_game_id") is not None:
            previous_sources = [g for g in history if g["game_id"] == row["previous_game_id"]]
            valid_previous = (
                len(previous_sources) == 1
                and previous_sources[0]["season"] == reference["season"]
                and row["team_id"]
                in (previous_sources[0]["home_team_id"], previous_sources[0]["away_team_id"])
                and previous_sources[0]["game_status"] == "final"
                and previous_sources[0]["kickoff_at"] < reference["target_kickoff_at"]
            )
            check(valid_previous, f"temporal: {key}: previous game is not a prior played team game")
    current = snapshot(rows)
    if baseline is not None:
        for key, old in baseline.items():
            new = current.get(key)
            if new and new["source_fingerprint"] == old["source_fingerprint"]:
                check(new == old, f"Unchanged semantic row persistence clocks changed: {key}")
    hours = [
        r["rest_hours_since_previous_kickoff"]
        for r in rows
        if isinstance(r.get("rest_hours_since_previous_kickoff"), (int, float))
        and isfinite(r["rest_hours_since_previous_kickoff"])
    ]
    return {
        "feature_version": VERSION,
        "target_games": len(targets),
        "expected_team_rows": len(targets) * 2,
        "team_rows": len(rows),
        "cold_start_rows": sum(r.get("previous_game_id") is None for r in rows),
        "rows_with_previous_game": sum(r.get("previous_game_id") is not None for r in rows),
        "rest_hours": {
            "min": min(hours) if hours else None,
            "median": median(hours) if hours else None,
            "max": max(hours) if hours else None,
        },
        "short_rest_count": sum(r.get("short_rest_flag") is True for r in rows),
        "extended_rest_count": sum(r.get("extended_rest_flag") is True for r in rows),
        "prior_14_distribution": dict(Counter(r.get("games_in_prior_14_days") for r in rows)),
        "prior_21_distribution": dict(Counter(r.get("games_in_prior_21_days") for r in rows)),
        "temporal_violations": sum(v.startswith("temporal:") for v in violations),
        "fingerprint_violations": sum(v.startswith("fingerprint:") for v in violations),
        "idempotence_baseline_checked": baseline is not None,
        "violations": violations,
        "snapshot": current,
    }


def validate_rest_context(engine, seasons, *, baseline=None):
    reports = {}
    for season in normalize_seasons(seasons):
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                reports[str(season)] = validate_rows(
                    load_games(connection, season),
                    load_stored(connection, season),
                    baseline=baseline[str(season)]["snapshot"] if baseline is not None else None,
                )
    return reports
