"""Bulk source reads, fail-closed perspective joins, and exact 122-column arrays."""

from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime
from numbers import Integral, Real

import numpy as np
from sqlalchemy import bindparam, text

from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.definitions import MATRIX_STORAGE_NAMES
from nfl_quant.models.spread_home_margin.dataset import DATA_FIELDS, target_array
from nfl_quant.models.spread_home_margin.dataset import feature_array as matrix_array
from nfl_quant.models.spread_home_margin_elo_v1.definitions import (
    ELO_FEATURE_COLUMNS,
    HISTORICAL_ELO_VERSION,
    MATRIX_VERSION,
    PROSPECTIVE_ELO_VERSION,
    TARGET_NAME,
    feature_contract,
)

HISTORICAL_SQL = text(
    "SELECT e.* FROM features.team_game_elo_context e "
    "WHERE e.feature_version = :version AND e.game_id IN :game_ids "
    "ORDER BY e.game_id, e.team_id"
).bindparams(bindparam("game_ids", expanding=True))

_MATRIX_SELECT = (
    "SELECT "
    + ", ".join(
        f"m.{MATRIX_STORAGE_NAMES.get(field, field)} AS c{index}"
        for index, field in enumerate(DATA_FIELDS)
    )
    + " FROM models.game_feature_matrix AS m "
)
LOAD_WEEK_SQL = text(
    _MATRIX_SELECT + "WHERE m.matrix_version = :matrix_version "
    "AND m.season = :season AND m.week = :week ORDER BY m.kickoff_at, m.game_id"
)
LOAD_TRAINING_SQL = text(
    _MATRIX_SELECT + "WHERE m.matrix_version = :matrix_version "
    "AND m.game_status = 'final' AND m.target_home_margin IS NOT NULL "
    "AND m.kickoff_at < :cutoff ORDER BY m.kickoff_at, m.game_id"
)


def load_matrix_rows(connection, statement, params):
    """Decode the neutral Matrix V1 logical column contract in one bulk read."""
    return [
        {field: row[f"c{index}"] for index, field in enumerate(DATA_FIELDS)}
        for row in connection.execute(statement, params).mappings()
    ]


def normalize_target(season, week):
    return integer(season, "season", 2018), integer(week, "week")


def target_week_cutoff(rows, season, week):
    """Retain final games when deriving the full-week lower kickoff boundary."""
    if not rows:
        raise ValueError("No target-week matrix rows")
    seen, kickoffs = set(), []
    for row in rows:
        for field in ("game_id", "home_team_id", "away_team_id"):
            integer(row.get(field), field, 1)
        if row["game_id"] in seen:
            raise ValueError("Duplicate target-week game ID")
        seen.add(row["game_id"])
        if row.get("matrix_version") != MATRIX_VERSION:
            raise ValueError("Wrong matrix version; expected game_matrix_v1")
        normalize_target(row.get("season"), row.get("week"))
        if row["season"] != season or row["week"] != week:
            raise ValueError("Wrong target season/week")
        if row.get("game_status") not in ("final", "scheduled"):
            raise ValueError("Unsupported target-week status; expected final or scheduled")
        kickoffs.append(instant(row.get("kickoff_at")))
    return min(kickoffs)


PROSPECTIVE_SQL = text(
    "SELECT e.* FROM features.team_game_elo_prospective e "
    "WHERE e.feature_version = :version AND e.game_id IN :game_ids "
    "ORDER BY e.game_id, e.team_id"
).bindparams(bindparam("game_ids", expanding=True))


def load_elo_rows(connection, game_ids, *, prospective):
    if not game_ids:
        return []
    return [
        dict(r)
        for r in connection.execute(
            PROSPECTIVE_SQL if prospective else HISTORICAL_SQL,
            dict(
                version=PROSPECTIVE_ELO_VERSION if prospective else HISTORICAL_ELO_VERSION,
                game_ids=sorted(game_ids),
            ),
        ).mappings()
    ]


def integer(value, name, minimum=0):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Integral) or value < minimum:
        raise ValueError(f"Invalid {name}")
    return int(value)


def instant(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("kickoff must be timezone-aware")
    return value.astimezone(UTC)


def rating(value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise ValueError("Elo rating must be finite numeric and non-null")
    try:
        result = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Invalid Elo rating") from exc
    if not np.isfinite(result):
        raise ValueError("Elo rating must be finite")
    return result


def source_hash(row):
    value = row.get("source_fingerprint")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing source_fingerprint")
    return value


def join_elo(matrix_rows, elo_rows, *, prospective):
    version = PROSPECTIVE_ELO_VERSION if prospective else HISTORICAL_ELO_VERSION
    games, by_game = {}, defaultdict(list)
    for raw in matrix_rows:
        if not isinstance(raw, Mapping):
            raise ValueError("Matrix row must be a mapping")
        game = dict(raw)
        for field in ("game_id", "home_team_id", "away_team_id"):
            game[field] = integer(game.get(field), field, 1)
        game["season"] = integer(game.get("season"), "season", 2018)
        if game.get("week") is not None:
            game["week"] = integer(game["week"], "week")
        if game["home_team_id"] == game["away_team_id"]:
            raise ValueError("Matrix teams must differ")
        if game["game_id"] in games:
            raise ValueError("Duplicate Matrix game ID")
        if game.get("matrix_version") != MATRIX_VERSION:
            raise ValueError("Wrong Matrix version")
        if game.get("game_status") != ("scheduled" if prospective else "final"):
            raise ValueError("Wrong Matrix game status")
        if not prospective and game.get(TARGET_NAME) is None:
            raise ValueError("Training Matrix row must have a non-null target_home_margin")
        if game.get("season_phase") not in ("regular", "postseason"):
            raise ValueError("Invalid Matrix phase")
        if not isinstance(game.get("neutral_site"), (bool, np.bool_)):
            raise ValueError("Matrix neutral_site must be boolean")
        game["kickoff_at"] = instant(game.get("kickoff_at"))
        source_hash(game)
        games[game["game_id"]] = game
    for row in elo_rows:
        if not isinstance(row, Mapping):
            raise ValueError("Elo row must be a mapping")
        gid = integer(row.get("game_id"), "Elo game_id", 1)
        if gid not in games:
            raise ValueError("Unexpected Elo game ID")
        by_game[gid].append(row)
    joined = []
    for gid, game in games.items():
        perspectives = by_game[gid]
        if len(perspectives) != 2:
            raise ValueError("Expected exactly two Elo perspectives")
        teams = [integer(r.get("team_id"), "Elo team_id", 1) for r in perspectives]
        if len(set(teams)) != 2 or set(teams) != {game["home_team_id"], game["away_team_id"]}:
            raise ValueError("Duplicate or wrong Elo team")
        by_team = dict(zip(teams, perspectives, strict=True))
        result = dict(game)
        for side, other in (("home", "away"), ("away", "home")):
            elo = by_team[game[f"{side}_team_id"]]
            if elo.get("feature_version") != version:
                raise ValueError("Wrong Elo version")
            if not isinstance(elo.get("is_home"), (bool, np.bool_)) or bool(elo["is_home"]) != (
                side == "home"
            ):
                raise ValueError("Wrong Elo orientation")
            if integer(elo.get("opponent_team_id"), "opponent", 1) != game[f"{other}_team_id"]:
                raise ValueError("Wrong Elo opponent")
            integer(elo.get("season"), "Elo season", 2018)
            if elo.get("week") is not None:
                integer(elo["week"], "Elo week")
            for field in ("season", "week", "season_phase"):
                if field not in elo or elo[field] != game[field]:
                    raise ValueError(f"Elo {field} mismatch")
            if instant(elo.get("target_kickoff_at")) != game["kickoff_at"]:
                raise ValueError("Elo kickoff mismatch")
            if (
                not isinstance(elo.get("neutral_site"), (bool, np.bool_))
                or elo["neutral_site"] != game["neutral_site"]
            ):
                raise ValueError("Elo neutral_site disagreement")
            result[f"{side}_pregame_elo_rating"] = rating(elo.get("pregame_elo_rating"))
            result[f"{side}_elo_source_fingerprint"] = source_hash(elo)
        joined.append(result)
    joined.sort(key=lambda r: (r["kickoff_at"], r["game_id"]))
    feature_array(joined)
    if not prospective:
        target_array(joined)
    return joined


def feature_array(rows):
    feature_contract()
    extra = np.empty((len(rows), 2), dtype=np.float64)
    for i, row in enumerate(rows):
        for j, name in enumerate(ELO_FEATURE_COLUMNS):
            extra[i, j] = rating(row.get(name))
    return np.column_stack((matrix_array(rows), extra))


def data_fingerprint(rows, *, training):
    ordered = sorted(rows, key=lambda r: (instant(r["kickoff_at"]), r["game_id"]))
    labels = target_array(ordered) if training else None
    payload = []
    for i, row in enumerate(ordered):
        entry = [
            int(row["game_id"]),
            source_hash(row),
            row["home_elo_source_fingerprint"],
            row["away_elo_source_fingerprint"],
            rating(row["home_pregame_elo_rating"]),
            rating(row["away_pregame_elo_rating"]),
        ]
        if training:
            entry.append(float(labels[i]))
        payload.append(entry)
    return build_source_record_hash(
        dict(
            contract=feature_contract(),
            population="training" if training else "target",
            games=payload,
        )
    )
