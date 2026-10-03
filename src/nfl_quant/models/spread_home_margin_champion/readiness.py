"""Read-only, independent coverage checks for the frozen operational champion."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from sqlalchemy import text

from nfl_quant.models.spread_home_margin.dataset import feature_array, target_array
from nfl_quant.models.spread_home_margin_champion import definitions as champion
from nfl_quant.models.spread_home_margin_elo_v1 import dataset as data
from nfl_quant.models.spread_home_margin_elo_v1 import definitions as elo

READINESS_VERSION = "spread_home_margin_champion_readiness_v1"
METADATA = (
    "game_id",
    "season",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
    "game_status",
    "season_phase",
    "neutral_site",
)
LOAD_CORE_WEEK_SQL = text(
    "SELECT " + ", ".join(METADATA) + " FROM core.game "
    "WHERE season = :season AND week = :week ORDER BY kickoff_at, game_id"
)


@dataclass(frozen=True, slots=True)
class ChampionReadinessReport:
    readiness_version: str
    champion_contract_version: str
    active_model_version: str
    matrix_version: str
    historical_elo_version: str
    prospective_elo_version: str
    season: int
    week: int
    cutoff_at: datetime | None
    canonical_week_games: int
    matrix_week_games: int
    final_week_games: int
    scheduled_targets: int
    training_games: int
    historical_elo_rows: int
    expected_historical_elo_rows: int
    prospective_elo_rows: int
    expected_prospective_elo_rows: int
    missing_matrix_games: int
    extra_matrix_games: int
    missing_historical_elo_games: int
    missing_prospective_elo_games: int
    matrix_metadata_violations: int
    historical_elo_pair_violations: int
    prospective_elo_pair_violations: int
    clock_violations: int
    predictor_contract_violations: int
    violations: tuple[str, ...]

    @property
    def violation_count(self):
        return len(self.violations)

    @property
    def ready(self):
        return not self.violations


def _contract():
    champion.validate_contract()
    contract = elo.feature_contract()
    for key, expected in (
        ("model_version", "spread_home_margin_ridge_elo_v1"),
        ("matrix_version", "game_matrix_v1"),
        ("historical_elo_version", "team_game_elo_context_v1"),
        ("prospective_elo_version", "team_game_elo_prospective_v1"),
    ):
        if contract[key] != expected:
            raise ValueError(f"Frozen Elo {key} drift")


def _game(row, *, matrix):
    for field in ("game_id", "home_team_id", "away_team_id"):
        data.integer(row.get(field), field, 1)
    data.normalize_target(row.get("season"), row.get("week"))
    if row["home_team_id"] == row["away_team_id"]:
        raise ValueError("HOME and AWAY must differ")
    data.instant(row.get("kickoff_at"))
    if row.get("season_phase") not in ("regular", "postseason"):
        raise ValueError("Unsupported season phase")
    if row.get("game_status") not in ("final", "scheduled"):
        raise ValueError("Unsupported game status")
    if not isinstance(row.get("neutral_site"), (bool, np.bool_)):
        raise ValueError("neutral_site must be boolean")
    if matrix:
        if row.get("matrix_version") != "game_matrix_v1":
            raise ValueError("Wrong Matrix version")
        data.source_hash(row)


def _pair(game, rows, version):
    if len(rows) != 2:
        raise ValueError("Expected exactly two perspectives")
    teams = [data.integer(r.get("team_id"), "team_id", 1) for r in rows]
    if len(set(teams)) != 2 or set(teams) != {game["home_team_id"], game["away_team_id"]}:
        raise ValueError("Wrong or duplicate Elo teams")
    for row in rows:
        home = row["team_id"] == game["home_team_id"]
        if row.get("feature_version") != version:
            raise ValueError("Wrong Elo version")
        if not isinstance(row.get("is_home"), (bool, np.bool_)) or row["is_home"] != home:
            raise ValueError("Wrong Elo orientation")
        opponent = game["away_team_id"] if home else game["home_team_id"]
        if data.integer(row.get("opponent_team_id"), "opponent", 1) != opponent:
            raise ValueError("Wrong Elo opponent")
        data.normalize_target(row.get("season"), row.get("week"))
        for field in ("season", "week", "season_phase", "neutral_site"):
            if field not in row or row[field] != game[field]:
                raise ValueError(f"Elo {field} mismatch")
        if not isinstance(row.get("neutral_site"), (bool, np.bool_)):
            raise ValueError("Elo neutral_site must be boolean")
        if data.instant(row.get("target_kickoff_at")) != data.instant(game["kickoff_at"]):
            raise ValueError("Elo kickoff mismatch")
        data.rating(row.get("pregame_elo_rating"))
        data.source_hash(row)


def assess_readiness(
    core_rows, week_rows, training_rows, historical_rows, prospective_rows, *, season, week
):
    """Assess an already loaded snapshot without fitting or writing outputs."""
    season, week = data.normalize_target(season, week)
    violations = []
    counts = defaultdict(int)

    def issue(category, message):
        counts[category] += 1
        violations.append(f"{category}: {message}")

    try:
        _contract()
    except ValueError as exc:
        issue("predictor_contract_violations", str(exc))
    populations = {}
    for name, rows in (
        ("canonical", core_rows),
        ("matrix", week_rows),
        ("training", training_rows),
    ):
        games = {}
        if not rows:
            issue("matrix_metadata_violations", f"No {name} games")
        for row in rows:
            try:
                _game(row, matrix=name != "canonical")
                gid = row["game_id"]
                if gid in games:
                    raise ValueError("Duplicate game ID")
                if name != "training" and (row["season"], row["week"]) != (season, week):
                    raise ValueError("Wrong requested season/week")
                games[gid] = row
            except (ValueError, KeyError, TypeError) as exc:
                issue("matrix_metadata_violations", f"{name}: {exc}")
        populations[name] = games
    core, matrix, training = (populations[n] for n in ("canonical", "matrix", "training"))
    for key, ids in (
        ("missing_matrix_games", core.keys() - matrix.keys()),
        ("extra_matrix_games", matrix.keys() - core.keys()),
    ):
        for gid in sorted(ids):
            issue(key, str(gid))
    for gid in sorted(core.keys() & matrix.keys()):
        if any(core[gid][field] != matrix[gid][field] for field in METADATA):
            issue("matrix_metadata_violations", f"Core/Matrix mismatch for {gid}")
    cutoff = None
    try:
        cutoff = data.target_week_cutoff(week_rows, season, week)
    except (ValueError, KeyError, TypeError) as exc:
        issue("clock_violations", str(exc))
    targets = [r for r in week_rows if r.get("game_status") == "scheduled"]
    if not targets:
        issue("matrix_metadata_violations", "No scheduled targets")
    for name, rows in (("training", training_rows), ("targets", targets)):
        for row in rows:
            try:
                if cutoff is not None:
                    kickoff = data.instant(row.get("kickoff_at"))
                    if (name == "training" and kickoff >= cutoff) or (
                        name == "targets" and kickoff < cutoff
                    ):
                        raise ValueError(f"{name} kickoff violates cutoff")
                else:
                    raise ValueError("No valid full-week cutoff")
            except ValueError as exc:
                issue("clock_violations", str(exc))
            try:
                feature_array([row])
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                issue("predictor_contract_violations", f"{name}: {exc}")
            try:
                if name == "training":
                    if row.get("game_status") != "final":
                        raise ValueError("Training must be final")
                    target_array([row])
                elif row.get("target_home_margin") is not None:
                    raise ValueError("Scheduled target carries a label")
            except (ValueError, TypeError, KeyError) as exc:
                issue("matrix_metadata_violations", str(exc))
    target_ids = {r["game_id"] for r in matrix.values() if r["game_status"] == "scheduled"}
    if target_ids & training.keys():
        issue("matrix_metadata_violations", "Training and targets overlap")
    for name, games, rows, version in (
        ("historical", training, historical_rows, "team_game_elo_context_v1"),
        (
            "prospective",
            {gid: matrix[gid] for gid in target_ids},
            prospective_rows,
            "team_game_elo_prospective_v1",
        ),
    ):
        grouped = defaultdict(list)
        for row in rows:
            try:
                gid = data.integer(row.get("game_id"), "Elo game_id", 1)
                if gid not in games:
                    raise ValueError("Unexpected Elo game")
                grouped[gid].append(row)
            except ValueError as exc:
                issue(f"{name}_elo_pair_violations", str(exc))
        for gid in sorted(games, key=lambda g: (data.instant(games[g]["kickoff_at"]), g)):
            pair = grouped[gid]
            if len(pair) < 2:
                issue(f"missing_{name}_elo_games", str(gid))
            try:
                _pair(games[gid], pair, version)
            except (ValueError, KeyError, TypeError) as exc:
                issue(f"{name}_elo_pair_violations", f"{gid}: {exc}")
    return ChampionReadinessReport(
        READINESS_VERSION,
        champion.CHAMPION_CONTRACT_VERSION,
        champion.ACTIVE_MODEL_VERSION,
        "game_matrix_v1",
        "team_game_elo_context_v1",
        "team_game_elo_prospective_v1",
        season,
        week,
        cutoff,
        len(core_rows),
        len(week_rows),
        sum(r.get("game_status") == "final" for r in week_rows),
        len(targets),
        len(training_rows),
        len(historical_rows),
        2 * len(training_rows),
        len(prospective_rows),
        2 * len(targets),
        *(
            counts[key]
            for key in (
                "missing_matrix_games",
                "extra_matrix_games",
                "missing_historical_elo_games",
                "missing_prospective_elo_games",
                "matrix_metadata_violations",
                "historical_elo_pair_violations",
                "prospective_elo_pair_violations",
                "clock_violations",
                "predictor_contract_violations",
            )
        ),
        tuple(violations),
    )


def validate_readiness(engine, season, week):
    """Bulk-load one snapshot, then assess it after closing the connection."""
    season, week = data.normalize_target(season, week)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            core = [
                dict(r)
                for r in connection.execute(
                    LOAD_CORE_WEEK_SQL, dict(season=season, week=week)
                ).mappings()
            ]
            matrix = data.load_matrix_rows(
                connection,
                data.LOAD_WEEK_SQL,
                dict(matrix_version=elo.MATRIX_VERSION, season=season, week=week),
            )
            try:
                cutoff = data.target_week_cutoff(matrix, season, week)
            except ValueError:
                cutoff = None
            training = (
                data.load_matrix_rows(
                    connection,
                    data.LOAD_TRAINING_SQL,
                    dict(matrix_version=elo.MATRIX_VERSION, cutoff=cutoff),
                )
                if cutoff is not None
                else []
            )
            historical = data.load_elo_rows(
                connection, {r["game_id"] for r in training}, prospective=False
            )
            prospective = data.load_elo_rows(
                connection,
                {r["game_id"] for r in matrix if r.get("game_status") == "scheduled"},
                prospective=True,
            )
    return assess_readiness(
        core, matrix, training, historical, prospective, season=season, week=week
    )
