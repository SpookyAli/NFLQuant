"""QB1 selection and strict-kickoff continuity, without target-game participation."""

from bisect import bisect_left
from collections import defaultdict

from nfl_quant.core.games.normalization import GAME_TYPE_MAPPING
from nfl_quant.features.team_game_qb_context.definitions import QB_CONTEXT_VERSION
from nfl_quant.features.team_game_qb_context.fingerprint import context_fingerprint
from nfl_quant.features.team_game_qb_context.sources import check_mapping_date


class SourceIndex:
    def __init__(self, sources):
        self.weekly = defaultdict(list)
        self.snapshots = defaultdict(lambda: defaultdict(list))
        for row in sources:
            if row["source_era"] == "weekly":
                if row["week"] is None:
                    continue
                self.weekly[row["team_id"], row["season"], row["week"]].append(row)
            else:
                self.snapshots[row["team_id"]][row["snapshot_at"]].append(row)
        self.times = {team: sorted(values) for team, values in self.snapshots.items()}

    def select(self, game, team_id):
        if game["season"] <= 2024:
            aligned = self.weekly[team_id, game["season"], game["week"]]
            selected = []
            for row in aligned:
                phase = GAME_TYPE_MAPPING.get(row["game_type"])
                if phase is None or phase.season_phase != game["season_phase"]:
                    continue
                if phase.round_code is not None and phase.round_code != game.get("round_code"):
                    continue
                selected.append(row)
            stamp = None
        else:
            times = self.times.get(team_id, [])
            offset = bisect_left(times, game["kickoff_at"]) - 1
            stamp = times[offset] if offset >= 0 else None
            selected = self.snapshots[team_id][stamp] if stamp is not None else []
        for row in selected:
            check_mapping_date(row, game["kickoff_at"])
        candidates = (
            [
                r
                for r in selected
                if r["formation"] == "Offense"
                and r["depth_position"] == "QB"
                and str(r["depth_team"]) == "1"
            ]
            if game["season"] <= 2024
            else [r for r in selected if r["pos_abb"] == "QB" and r["pos_rank"] == 1]
        )
        ids = {r["player_id"] for r in candidates if r["player_id"] is not None}
        partitions = {r["source_partition_season"] for r in selected}
        if len(partitions) > 1:
            raise ValueError("Latest team snapshot spans conflicting source partitions")
        return {
            "qb1_player_id": next(iter(ids)) if len(ids) == 1 else None,
            "qb1_candidate_count": len(ids),
            "qb1_resolution_status": "resolved"
            if len(ids) == 1
            else "ambiguous"
            if len(ids) > 1
            else "missing",
            "source_era": "weekly" if game["season"] <= 2024 else "snapshot",
            "source_partition_season": next(iter(partitions), game["season"]),
            "source_snapshot_at": stamp,
        }, selected


def build_context_rows(games, sources):
    """Build both teams, retaining all available strict-prior canonical game history."""
    if len({g["game_id"] for g in games}) != len(games):
        raise ValueError("Duplicate canonical game")
    index, histories, result = SourceIndex(sources), defaultdict(list), []
    for game in sorted(games, key=lambda g: (g["kickoff_at"], g["game_id"])):
        if game["kickoff_at"].utcoffset() is None:
            raise ValueError("Canonical kickoff must be timezone-aware")
        if game["home_team_id"] == game["away_team_id"]:
            raise ValueError("Canonical game teams must differ")
        for side, other in (("home", "away"), ("away", "home")):
            team = game[f"{side}_team_id"]
            resolution, selected = index.select(game, team)
            prior = [r for r in histories[team] if r["target_kickoff_at"] < game["kickoff_at"]]
            season_prior = [r for r in prior if r["season"] == game["season"]]
            player = resolution["qb1_player_id"]
            previous = season_prior[-1]["qb1_player_id"] if season_prior else None
            same = sum(r["qb1_player_id"] == player for r in season_prior) if player else None
            denominator = sum(r["qb1_player_id"] is not None for r in season_prior)
            consecutive = 0
            for row in reversed(prior):
                if player is None or row["qb1_player_id"] != player:
                    break
                consecutive += 1
            changes = sum(
                a["qb1_player_id"] != b["qb1_player_id"]
                for a, b in zip(season_prior, season_prior[1:], strict=False)
                if a["qb1_player_id"] is not None and b["qb1_player_id"] is not None
            )
            observed = [r["observed_at"] for r in selected] + [
                r["source_max_observed_at"] for r in prior if r["source_max_observed_at"]
            ]
            row = {
                "game_id": game["game_id"],
                "team_id": team,
                "opponent_team_id": game[f"{other}_team_id"],
                "is_home": side == "home",
                "target_kickoff_at": game["kickoff_at"],
                "feature_version": QB_CONTEXT_VERSION,
                **resolution,
                "source_history_rows": len(prior),
                "source_slice_rows": len(selected),
                "source_max_observed_at": max(observed, default=None),
                "qb1_changed_from_previous_game": int(player != previous)
                if player is not None and previous is not None
                else None,
                "qb1_prior_team_games": sum(r["qb1_player_id"] == player for r in prior)
                if player is not None
                else None,
                "qb1_prior_season_games": same,
                "qb1_consecutive_team_games": consecutive if player is not None else None,
                "team_qb1_changes_season_prior": changes,
                "qb1_season_share_prior": same / denominator
                if player is not None and denominator
                else None,
            }
            row["source_fingerprint"] = context_fingerprint(
                row, [r["source_record_hash"] for r in selected], prior
            )
            result.append(row)
            histories[team].append({**row, "season": game["season"]})
    return result
