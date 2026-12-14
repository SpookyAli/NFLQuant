"""Independent opponent schedules and coverage-aware, source-clock-safe aggregates."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from math import fsum, isfinite
from numbers import Real
from typing import Any

from nfl_quant.features.opponent_defensive_context.definitions import (
    COLLECTIVE_COUNT_FIELDS,
    COLLECTIVE_FIELDS,
    COLLECTIVE_METRICS,
    EPA_FIELD,
    GAME_FIELDS,
    METADATA_FIELDS,
    OPPONENT_DEFENSIVE_CONTEXT_VERSION,
    POSITION_GROUPS,
    POSITIONAL_AVERAGES,
    POSITIONAL_FIELDS,
    POSITIONAL_RATIOS,
    PREDICTION_CONTEXT_FIELDS,
)
from nfl_quant.features.player_game_usage.definitions import STAT_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import SEASON_PHASES, WINDOW_SIZES
from nfl_quant.features.player_usage_share.definitions import TEAM_INTEGER_MAX, TEAM_YARDAGE_MIN
from nfl_quant.features.team_game_pbp.definitions import TEAM_GAME_PBP_FEATURE_VERSION
from nfl_quant.ingestion.nflverse.player_stats_contract import integer


def _rows(values, label):
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise ValueError(f"{label} must be an iterable of mappings")
    rows = list(values)
    if any(not isinstance(row, Mapping) for row in rows):
        raise ValueError(f"Each {label} row must be a mapping")
    return rows


def _required(row, fields):
    missing = set(fields) - row.keys()
    if missing:
        raise ValueError(f"Missing required fields: {sorted(missing)}")


def _utc(value, field):
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        return value.astimezone(UTC)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{field} must be a timezone-aware datetime representable in UTC") from exc


def _identities(row, names):
    return {name: integer(row[name], name, 1, TEAM_INTEGER_MAX) for name in names}


def _period(row):
    season = integer(row["season"], "season", 1920, 32767)
    phase = row["season_phase"]
    if not isinstance(phase, str) or phase not in SEASON_PHASES:
        raise ValueError(f"season_phase must be one of {SEASON_PHASES}")
    return dict(season=season, season_phase=phase)


def _position(value):
    if not isinstance(value, str) or value not in POSITION_GROUPS:
        raise ValueError(f"position_group must be one of {POSITION_GROUPS}")
    return value


def _games(rows):
    games = {}
    for row in rows:
        _required(row, GAME_FIELDS)
        value = {**_identities(row, ("game_id", "home_team_id", "away_team_id")), **_period(row)}
        if value["home_team_id"] == value["away_team_id"]:
            raise ValueError("Historical home_team_id and away_team_id must be distinct")
        value.update(
            {name: _utc(row[name], name) for name in ("kickoff_at", "completed_at", "available_at")}
        )
        if not value["kickoff_at"] < value["completed_at"] <= value["available_at"]:
            raise ValueError("Game requires kickoff_at < completed_at <= available_at")
        identity = value["game_id"]
        if identity in games:
            raise ValueError(f"Duplicate historical game: {identity}")
        games[identity] = value
    return games


def _contexts(rows):
    output, seen = [], set()
    for row in rows:
        _required(row, PREDICTION_CONTEXT_FIELDS)
        value = {
            **_identities(row, ("game_id", "player_id", "team_id", "opponent_team_id")),
            **_period(row),
        }
        if value["team_id"] == value["opponent_team_id"]:
            raise ValueError("Context team_id and opponent_team_id must be distinct")
        kickoff = _utc(row["kickoff_at"], "kickoff_at")
        cutoff = _utc(row["information_cutoff_at"], "information_cutoff_at")
        if cutoff > kickoff:
            raise ValueError("information_cutoff_at must be <= kickoff_at")
        position = _position(row["position_group"])
        position_at = row["position_available_at"]
        if position == "UNKNOWN":
            if position_at is not None:
                raise ValueError("UNKNOWN requires position_available_at=None")
        else:
            position_at = _utc(position_at, "position_available_at")
            if position_at >= cutoff:
                raise ValueError(
                    "position_available_at must be strictly before information_cutoff_at"
                )
        identity = (value["game_id"], value["player_id"], cutoff)
        if identity in seen:
            raise ValueError(f"Duplicate prediction-context identity: {identity}")
        seen.add(identity)
        output.append(
            {
                **value,
                "position_group": position,
                "target_kickoff_at": kickoff,
                "information_cutoff_at": cutoff,
                "position_available_at": position_at,
            }
        )
    return sorted(
        output,
        key=lambda row: (
            row["target_kickoff_at"],
            row["game_id"],
            row["player_id"],
            row["information_cutoff_at"],
        ),
    )


def _epa(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{EPA_FIELD} must be finite signed numeric or None")
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{EPA_FIELD} must be finite") from exc
    if not isfinite(result):
        raise ValueError(f"{EPA_FIELD} must be finite")
    return result


def _collective_values(row):
    if row["feature_version"] != TEAM_GAME_PBP_FEATURE_VERSION:
        raise ValueError(f"feature_version must be {TEAM_GAME_PBP_FEATURE_VERSION}")
    values = {
        name: integer(row[name], name, 0, TEAM_INTEGER_MAX) for name in COLLECTIVE_COUNT_FIELDS
    }
    values[EPA_FIELD] = _epa(row[EPA_FIELD])
    plays = values["defense_plays"]
    if (plays == 0) != (values[EPA_FIELD] is None):
        raise ValueError("Zero defense_plays requires null EPA; positive plays requires finite EPA")
    for field in (
        "defense_successes_allowed",
        "defense_explosive_plays_allowed",
        "defense_dropbacks_faced",
        "defense_designed_rushes_faced",
        "defense_drives_faced",
    ):
        if values[field] > plays:
            raise ValueError(f"{field} exceeds defense_plays")
    for field, total in (
        ("neutral_dropbacks_faced", "defense_dropbacks_faced"),
        ("neutral_designed_rushes_faced", "defense_designed_rushes_faced"),
    ):
        if values[field] > values[total]:
            raise ValueError(f"{field} exceeds {total}")
    return values


def _sources(rows, games, *, positional):
    index = {}
    required = POSITIONAL_FIELDS if positional else COLLECTIVE_FIELDS
    for row in rows:
        _required(row, required)
        value = _identities(row, ("game_id", "team_id", "opponent_team_id"))
        game = games.get(value["game_id"])
        if game is None:
            raise ValueError("Source game_id has no supplied historical game metadata")
        if value["team_id"] == value["opponent_team_id"] or {
            value["team_id"],
            value["opponent_team_id"],
        } != {game["home_team_id"], game["away_team_id"]}:
            raise ValueError(
                "Source defense/offense attribution must match historical participants"
            )
        available = _utc(row["available_at"], "available_at")
        if available < game["completed_at"]:
            raise ValueError("Source available_at must not precede historical completed_at")
        if not isinstance(row["source"], str) or not row["source"].strip():
            raise ValueError("source must be nonblank identifier text")
        if type(row["coverage_complete"]) is not bool or not row["coverage_complete"]:
            raise ValueError("coverage_complete must be explicitly True")
        value.update(available_at=available, source=row["source"].strip(), coverage_complete=True)
        if positional:
            value["position_group"] = _position(row["position_group"])
            value.update(
                {
                    name: integer(
                        row[name],
                        name,
                        TEAM_YARDAGE_MIN if name.endswith("yards") else 0,
                        TEAM_INTEGER_MAX,
                    )
                    for name in STAT_FIELDS
                }
            )
        else:
            value.update(feature_version=TEAM_GAME_PBP_FEATURE_VERSION, **_collective_values(row))
        identity = (value["game_id"], value["team_id"])
        if positional:
            identity = (*identity, value["position_group"])
        if identity in index:
            raise ValueError(
                f"Duplicate {'positional' if positional else 'collective'} source: {identity}"
            )
        index[identity] = value
    return index


def _collective(rows):
    result = {}
    for metric, (numerator, fields) in COLLECTIVE_METRICS.items():
        if numerator == EPA_FIELD:
            try:
                total = fsum(row[numerator] for row in rows if row[numerator] is not None)
            except OverflowError as exc:
                raise ValueError("Collective EPA aggregate must be finite") from exc
        else:
            total = sum(row[numerator] for row in rows)
        denominator = sum(row[field] for row in rows for field in fields) if fields else len(rows)
        result[metric] = total / denominator if denominator else None
    return result


def _positional(rows):
    totals = {field: sum(row[field] for row in rows) for field in STAT_FIELDS}
    result = {
        metric: totals[field] / len(rows) if rows else None
        for metric, field in POSITIONAL_AVERAGES.items()
    }
    result.update(
        {
            metric: totals[numerator] / totals[denominator] if totals[denominator] else None
            for metric, (numerator, denominator) in POSITIONAL_RATIOS.items()
        }
    )
    return result


def calculate_opponent_defensive_context(
    game_history: Iterable[Mapping[str, Any]],
    collective_history: Iterable[Mapping[str, Any]],
    positional_history: Iterable[Mapping[str, Any]],
    contexts: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return 84-field context rows; globally validate supplied versions before selection.

    Malformed/contradictory late inputs fail closed. Valid late versions never
    contribute to earlier values or coverage. Source facts remain caller-owned.
    """
    games = _games(_rows(game_history, "game_history"))
    collective = _sources(_rows(collective_history, "collective_history"), games, positional=False)
    positional = _sources(_rows(positional_history, "positional_history"), games, positional=True)
    targets = _contexts(_rows(contexts, "contexts"))
    histories = defaultdict(list)
    for game in sorted(games.values(), key=lambda row: (row["kickoff_at"], row["game_id"])):
        for team in (game["home_team_id"], game["away_team_id"]):
            histories[team].append(game)
    output = []
    for target in targets:
        cutoff = target["information_cutoff_at"]
        eligible = [
            game
            for game in histories.get(target["opponent_team_id"], ())
            if (
                game["season"] == target["season"]
                and game["season_phase"] == target["season_phase"] == "regular"
                and game["game_id"] != target["game_id"]
                and game["kickoff_at"] < target["target_kickoff_at"]
                and game["completed_at"] < cutoff
                and game["available_at"] < cutoff
            )
        ]
        metadata = {
            **target,
            "feature_version": OPPONENT_DEFENSIVE_CONTEXT_VERSION,
            "source_feature_version": TEAM_GAME_PBP_FEATURE_VERSION,
        }
        result = {name: metadata[name] for name in METADATA_FIELDS}
        for window, size in WINDOW_SIZES.items():
            selected = eligible if size is None else eligible[-size:]
            team_rows, position_rows = [], []
            for game in selected:
                key = (game["game_id"], target["opponent_team_id"])
                team_row = collective.get(key)
                if team_row is not None and team_row["available_at"] < cutoff:
                    team_rows.append(team_row)
                position_row = positional.get((*key, target["position_group"]))
                if (
                    target["position_group"] != "UNKNOWN"
                    and position_row is not None
                    and position_row["available_at"] < cutoff
                ):
                    position_rows.append(position_row)
            result[f"{window}_games"] = len(selected)
            result[f"{window}_collective_games"] = len(team_rows)
            result[f"{window}_positional_games"] = len(position_rows)
            result.update(
                {f"{window}_{name}": value for name, value in _collective(team_rows).items()}
            )
            result.update(
                {f"{window}_{name}": value for name, value in _positional(position_rows).items()}
            )
        output.append(result)
    return output
