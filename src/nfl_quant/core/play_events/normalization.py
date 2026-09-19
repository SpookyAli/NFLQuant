"""Pure normalization and canonical resolution for NFLverse play events."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class GameMapping:
    """Canonical game identity and participants."""

    game_id: int
    home_team_id: int
    away_team_id: int


def normalize_seasons(seasons: Sequence[int]) -> tuple[int, ...]:
    """Return unique seasons in ascending order."""

    normalized = tuple(sorted({int(season) for season in seasons}))
    if not normalized:
        raise ValueError("At least one season is required.")
    return normalized


def parse_game_clock(value: str | None) -> int | None:
    """Parse an MM:SS clock with at most 900 seconds remaining."""

    if value is None:
        return None
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{2}:[0-5][0-9]", value) is None:
        raise ValueError(f"Malformed game clock: {value!r}")
    minutes, seconds = map(int, value.split(":"))
    remaining = minutes * 60 + seconds
    if remaining > 900:
        raise ValueError(f"Game clock exceeds 900 seconds: {value!r}")
    return remaining


def normalize_binary_flag(value: int | float | None) -> bool | None:
    """Convert a nullable numeric zero/one flag, rejecting unexpected values."""

    if value is None:
        return None
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    raise ValueError(f"Unexpected binary flag: {value!r}")


def normalize_play_deleted(value: int | float | None = None) -> bool:
    """Missing/null NFLverse deletion flags mean the event is not deleted."""

    return normalize_binary_flag(value) or False


def build_game_mapping_index(rows: Sequence[Mapping[str, Any]]) -> dict[str, GameMapping]:
    """Index canonical game identities by source game ID."""

    return {
        row["external_id"]: GameMapping(
            int(row["game_id"]), int(row["home_team_id"]), int(row["away_team_id"])
        )
        for row in rows
    }


def build_team_mapping_index(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Index the source's unique external team codes."""

    return {row["external_id"]: int(row["team_id"]) for row in rows}


def normalize_integer(
    value: Any, *, field: str, minimum: int, maximum: int, nullable: bool = False
) -> int | None:
    """Reject missing, fractional, or out-of-range structural integers."""

    if value is None and nullable:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not minimum <= value <= maximum
        or int(value) != value
    ):
        raise ValueError(f"Invalid {field}: {value!r}")
    return int(value)


def build_event_values(
    raw: Mapping[str, Any],
    game_mappings: Mapping[str, GameMapping],
    team_mappings: Mapping[str, int],
) -> dict[str, Any]:
    """Resolve participants and build one canonical event, retaining structural plays."""

    identity = f"game {raw['source_game_id']!r}, play {raw['source_play_id']!r}"
    game = game_mappings.get(raw["source_game_id"])
    if game is None:
        raise ValueError(f"No canonical game mapping for {identity}")

    teams = {}
    for field in ("posteam", "defteam"):
        code = raw[field]
        team_id = None
        if code is not None:
            team_id = team_mappings.get(code)
            if team_id is None:
                raise ValueError(f"No canonical team mapping for {field} {code!r}, {identity}")
            if team_id not in (game.home_team_id, game.away_team_id):
                raise ValueError(f"{field} {code!r} is not a game participant for {identity}")
        teams[field] = team_id
    if teams["posteam"] is not None and teams["posteam"] == teams["defteam"]:
        raise ValueError(f"Possession and defense teams must be different for {identity}")

    try:
        values = {
            "game_id": game.game_id,
            "event_sequence": normalize_integer(
                raw["source_play_id"], field="event_sequence", minimum=0, maximum=2**63 - 1
            ),
            "drive_number": normalize_integer(
                raw["source_drive"],
                field="drive_number",
                minimum=-(2**31),
                maximum=2**31 - 1,
                nullable=True,
            ),
            "quarter": normalize_integer(
                raw["qtr"], field="quarter", minimum=-(2**15), maximum=2**15 - 1
            ),
            "down": normalize_integer(
                raw["down"], field="down", minimum=1, maximum=4, nullable=True
            ),
            "game_clock": raw["game_clock"],
            "quarter_seconds_remaining": parse_game_clock(raw["game_clock"]),
            "possession_team_id": teams["posteam"],
            "defense_team_id": teams["defteam"],
            "yards_to_go": raw["ydstogo"],
            "is_deleted": normalize_play_deleted(raw.get("play_deleted")),
        }
        for field in ("shotgun", "no_huddle", "qb_dropback", "qb_scramble"):
            values[field] = normalize_binary_flag(raw[field])
    except ValueError as exc:
        raise ValueError(f"{identity}: {exc}") from exc

    for field in (
        "play_type",
        "description",
        "yardline_100",
        "yards_gained",
        "pass_length",
        "pass_location",
        "air_yards",
        "yards_after_catch",
        "run_location",
        "run_gap",
        "score_differential",
        "ep",
        "epa",
        "wp",
        "wpa",
        "source_id",
        "ingestion_run_id",
        "source_record_hash",
        "observed_at",
    ):
        values[field] = raw[field]
    return values
