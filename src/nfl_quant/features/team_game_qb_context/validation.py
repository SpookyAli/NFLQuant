"""Independent selection and continuity audit; never calls the publisher/builder."""

from collections import Counter, defaultdict

from nfl_quant.core.games.normalization import GAME_TYPE_MAPPING
from nfl_quant.features.team_game_qb_context.definitions import FEATURE_FIELDS, QB_CONTEXT_VERSION
from nfl_quant.features.team_game_qb_context.fingerprint import context_fingerprint
from nfl_quant.features.team_game_qb_context.sources import check_mapping_date
from nfl_quant.ingestion.hashing import build_source_record_hash


def validate_context(games, sources, stored, players, seasons, *, raw_partition_counts):
    """Re-derive source candidates and strict temporal arithmetic independently."""
    failures, expected, by_team = [], {}, defaultdict(list)
    target_seasons = {g["season"] for g in games if g["season"] in seasons}
    for season in sorted(target_seasons):
        count = raw_partition_counts.get(season)
        if count is None or count <= 0:
            failures.append(
                f"No raw depth-chart source rows verified for season {season}; run ingestion first."
            )
    source_teams = defaultdict(list)
    for source in sources:
        source_teams[source["team_id"]].append(source)
    for game in sorted(games, key=lambda g: (g["kickoff_at"], g["game_id"])):
        for home in (True, False):
            team = game["home_team_id"] if home else game["away_team_id"]
            weekly = game["season"] <= 2024
            eligible = []
            for source in source_teams[team]:
                if weekly:
                    phase = GAME_TYPE_MAPPING.get(source.get("game_type"))
                    if (
                        source["source_era"] == "weekly"
                        and source["week"] is not None
                        and source["season"] == game["season"]
                        and source["week"] == game["week"]
                        and phase is not None
                        and phase.season_phase == game["season_phase"]
                        and (phase.round_code is None or phase.round_code == game.get("round_code"))
                    ):
                        eligible.append(source)
                elif (
                    source["source_era"] == "snapshot"
                    and source["snapshot_at"] < game["kickoff_at"]
                ):
                    eligible.append(source)
            stamp = max((s["snapshot_at"] for s in eligible), default=None) if not weekly else None
            selected = eligible if weekly else [s for s in eligible if s["snapshot_at"] == stamp]
            for source in selected:
                check_mapping_date(source, game["kickoff_at"])
            candidates = {
                s["player_id"]
                for s in selected
                if s["player_id"] is not None
                and (
                    (
                        weekly
                        and s["formation"] == "Offense"
                        and s["depth_position"] == "QB"
                        and str(s["depth_team"]) == "1"
                    )
                    or (not weekly and s["pos_abb"] == "QB" and s["pos_rank"] == 1)
                )
            }
            count = len(candidates)
            player = next(iter(candidates)) if count == 1 else None
            partitions = {s["source_partition_season"] for s in selected}
            if len(partitions) > 1:
                failures.append(f"Conflicting snapshot partitions: {game['game_id']}/{team}")
            prior = sorted(
                [p for p in by_team[team] if p["target_kickoff_at"] < game["kickoff_at"]],
                key=lambda p: (p["target_kickoff_at"], p["game_id"]),
            )
            same_season = [p for p in prior if p["season"] == game["season"]]
            resolved = [p for p in same_season if p["qb1_player_id"] is not None]
            numerator = len([p for p in resolved if p["qb1_player_id"] == player])
            change = None
            if same_season and player is not None and same_season[-1]["qb1_player_id"] is not None:
                change = int(same_season[-1]["qb1_player_id"] != player)
            consecutive = 0
            if player is not None:
                position = len(prior) - 1
                while position >= 0 and prior[position]["qb1_player_id"] == player:
                    consecutive += 1
                    position -= 1
            transitions = 0
            for i in range(1, len(same_season)):
                left, right = same_season[i - 1]["qb1_player_id"], same_season[i]["qb1_player_id"]
                if left is not None and right is not None and left != right:
                    transitions += 1
            observed = [s["observed_at"] for s in selected]
            observed.extend(
                p["source_max_observed_at"] for p in prior if p["source_max_observed_at"]
            )
            row = {
                "game_id": game["game_id"],
                "team_id": team,
                "opponent_team_id": game["away_team_id"] if home else game["home_team_id"],
                "is_home": home,
                "target_kickoff_at": game["kickoff_at"],
                "feature_version": QB_CONTEXT_VERSION,
                "qb1_player_id": player,
                "qb1_candidate_count": count,
                "qb1_resolution_status": {0: "missing", 1: "resolved"}.get(count, "ambiguous"),
                "source_era": "weekly" if weekly else "snapshot",
                "source_partition_season": min(partitions) if partitions else game["season"],
                "source_snapshot_at": stamp,
                "source_history_rows": len(prior),
                "source_slice_rows": len(selected),
                "source_max_observed_at": max(observed, default=None),
                "qb1_changed_from_previous_game": change,
                "qb1_prior_team_games": len([p for p in prior if p["qb1_player_id"] == player])
                if player is not None
                else None,
                "qb1_prior_season_games": numerator if player is not None else None,
                "qb1_consecutive_team_games": consecutive if player is not None else None,
                "team_qb1_changes_season_prior": transitions,
                "qb1_season_share_prior": numerator / len(resolved)
                if player is not None and resolved
                else None,
            }
            row["source_fingerprint"] = context_fingerprint(
                row, [s["source_record_hash"] for s in selected], prior
            )
            key = (game["game_id"], team, QB_CONTEXT_VERSION)
            if key in expected:
                failures.append(f"Duplicate canonical key: {key}")
            expected[key] = {**row, "season": game["season"]}
            by_team[team].append(expected[key])
    targets = {k: r for k, r in expected.items() if r["season"] in seasons}
    seen, coverage = set(), Counter()
    for row in stored:
        key = (row["game_id"], row["team_id"], row["feature_version"])
        if key in seen:
            failures.append(f"Duplicate feature key: {key}")
        seen.add(key)
        wanted = targets.get(key)
        if wanted is None:
            failures.append(f"Unexpected feature key: {key}")
            continue
        coverage[wanted["season"], row["source_era"], row["qb1_resolution_status"]] += 1
        if row["qb1_player_id"] is not None and row["qb1_player_id"] not in players:
            failures.append(f"Absent canonical player: {key}")
        for field in FEATURE_FIELDS:
            if row.get(field) != wanted[field]:
                failures.append(f"{key}: {field} differs: {row.get(field)!r} != {wanted[field]!r}")
    failures.extend(f"Missing feature key: {k}" for k in targets.keys() - seen)
    statuses = Counter(r["qb1_resolution_status"] for r in stored)
    return {
        "violations": failures,
        "expected_rows": len(targets),
        "stored_rows": len(stored),
        "raw_partition_row_counts": {
            season: raw_partition_counts.get(season) for season in seasons
        },
        "coverage": [
            {"season": s, "source_era": e, "resolution_status": status, "rows": n}
            for (s, e, status), n in sorted(coverage.items())
        ],
        **{f"{status}_count": statuses[status] for status in ("resolved", "missing", "ambiguous")},
        "resolution_rate": statuses["resolved"] / len(stored) if stored else 0.0,
    }


def no_op_snapshot(rows):
    """Capture semantic/provenance signatures and clocks for a read-only rerun audit."""
    return {
        f"{r['game_id']}/{r['team_id']}/{r['feature_version']}": {
            "values_hash": build_source_record_hash({f: r[f] for f in FEATURE_FIELDS}),
            "updated_at": r["updated_at"].isoformat(),
        }
        for r in rows
    }


def validate_no_op(before, after):
    return [] if before == after else ["No-op baseline differs in keys, values, or updated_at"]
