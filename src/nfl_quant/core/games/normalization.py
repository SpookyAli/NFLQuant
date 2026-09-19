"""NFL game normalization rules."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

NFLVERSE_TIMEZONE = ZoneInfo("America/Toronto")


@dataclass(frozen=True, slots=True)
class SeasonPhase:
    """Canonical representation of an NFL season phase."""

    season_phase: str
    round_code: str | None


GAME_TYPE_MAPPING = {
    "REG": SeasonPhase(
        season_phase="regular",
        round_code=None,
    ),
    "WC": SeasonPhase(
        season_phase="postseason",
        round_code="WC",
    ),
    "DIV": SeasonPhase(
        season_phase="postseason",
        round_code="DIV",
    ),
    "CON": SeasonPhase(
        season_phase="postseason",
        round_code="CON",
    ),
    "SB": SeasonPhase(
        season_phase="postseason",
        round_code="SB",
    ),
}


def normalize_game_type(game_type: str) -> SeasonPhase:
    """Map an NFLverse game type to the canonical representation."""

    try:
        return GAME_TYPE_MAPPING[game_type]
    except KeyError as exc:
        raise ValueError(
            f"Unsupported NFLverse game_type: {game_type}"
        ) from exc


def build_kickoff_at(
    gameday: date,
    gametime: time,
) -> datetime:
    """Convert an NFLverse Eastern kickoff time to UTC."""

    eastern = datetime.combine(
        gameday,
        gametime,
        tzinfo=NFLVERSE_TIMEZONE,
    )

    return eastern.astimezone(UTC)