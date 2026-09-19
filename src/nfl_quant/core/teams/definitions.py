"""Canonical NFL franchise definitions and NFLverse mappings."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class CanonicalTeam:
    """Stable canonical representation of an NFL franchise."""

    team_code: str
    canonical_name: str
    city: str
    nickname: str
    conference: str
    division: str
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class NFLverseTeamMapping:
    """Mapping from an NFLverse team code to a canonical franchise."""

    external_id: str
    team_code: str
    valid_from: date | None = None
    valid_to: date | None = None
    is_primary: bool = True


CANONICAL_TEAMS = (
    # AFC East
    CanonicalTeam("BUF", "Buffalo Bills", "Buffalo", "Bills", "AFC", "East"),
    CanonicalTeam("MIA", "Miami Dolphins", "Miami", "Dolphins", "AFC", "East"),
    CanonicalTeam("NE", "New England Patriots", "New England", "Patriots", "AFC", "East"),
    CanonicalTeam("NYJ", "New York Jets", "New York", "Jets", "AFC", "East"),

    # AFC North
    CanonicalTeam("BAL", "Baltimore Ravens", "Baltimore", "Ravens", "AFC", "North"),
    CanonicalTeam("CIN", "Cincinnati Bengals", "Cincinnati", "Bengals", "AFC", "North"),
    CanonicalTeam("CLE", "Cleveland Browns", "Cleveland", "Browns", "AFC", "North"),
    CanonicalTeam("PIT", "Pittsburgh Steelers", "Pittsburgh", "Steelers", "AFC", "North"),

    # AFC South
    CanonicalTeam("HOU", "Houston Texans", "Houston", "Texans", "AFC", "South"),
    CanonicalTeam("IND", "Indianapolis Colts", "Indianapolis", "Colts", "AFC", "South"),
    CanonicalTeam(
        "JAX",
        "Jacksonville Jaguars",
        "Jacksonville",
        "Jaguars",
        "AFC",
        "South",
    ),
    CanonicalTeam("TEN", "Tennessee Titans", "Tennessee", "Titans", "AFC", "South"),

    # AFC West
    CanonicalTeam("DEN", "Denver Broncos", "Denver", "Broncos", "AFC", "West"),
    CanonicalTeam("KC", "Kansas City Chiefs", "Kansas City", "Chiefs", "AFC", "West"),
    CanonicalTeam("LV", "Las Vegas Raiders", "Las Vegas", "Raiders", "AFC", "West"),
    CanonicalTeam(
        "LAC",
        "Los Angeles Chargers",
        "Los Angeles",
        "Chargers",
        "AFC",
        "West",
    ),

    # NFC East
    CanonicalTeam("DAL", "Dallas Cowboys", "Dallas", "Cowboys", "NFC", "East"),
    CanonicalTeam("NYG", "New York Giants", "New York", "Giants", "NFC", "East"),
    CanonicalTeam(
        "PHI",
        "Philadelphia Eagles",
        "Philadelphia",
        "Eagles",
        "NFC",
        "East",
    ),
    CanonicalTeam(
        "WAS",
        "Washington Commanders",
        "Washington",
        "Commanders",
        "NFC",
        "East",
    ),

    # NFC North
    CanonicalTeam("CHI", "Chicago Bears", "Chicago", "Bears", "NFC", "North"),
    CanonicalTeam("DET", "Detroit Lions", "Detroit", "Lions", "NFC", "North"),
    CanonicalTeam("GB", "Green Bay Packers", "Green Bay", "Packers", "NFC", "North"),
    CanonicalTeam("MIN", "Minnesota Vikings", "Minnesota", "Vikings", "NFC", "North"),

    # NFC South
    CanonicalTeam("ATL", "Atlanta Falcons", "Atlanta", "Falcons", "NFC", "South"),
    CanonicalTeam("CAR", "Carolina Panthers", "Carolina", "Panthers", "NFC", "South"),
    CanonicalTeam("NO", "New Orleans Saints", "New Orleans", "Saints", "NFC", "South"),
    CanonicalTeam("TB", "Tampa Bay Buccaneers", "Tampa Bay", "Buccaneers", "NFC", "South"),

    # NFC West
    CanonicalTeam("ARI", "Arizona Cardinals", "Arizona", "Cardinals", "NFC", "West"),
    CanonicalTeam(
        "LAR",
        "Los Angeles Rams",
        "Los Angeles",
        "Rams",
        "NFC",
        "West",
    ),
    CanonicalTeam("SF", "San Francisco 49ers", "San Francisco", "49ers", "NFC", "West"),
    CanonicalTeam("SEA", "Seattle Seahawks", "Seattle", "Seahawks", "NFC", "West"),
)


NFLVERSE_TEAM_MAPPINGS = (
    NFLverseTeamMapping("ARI", "ARI"),
    NFLverseTeamMapping("ATL", "ATL"),
    NFLverseTeamMapping("BAL", "BAL"),
    NFLverseTeamMapping("BUF", "BUF"),
    NFLverseTeamMapping("CAR", "CAR"),
    NFLverseTeamMapping("CHI", "CHI"),
    NFLverseTeamMapping("CIN", "CIN"),
    NFLverseTeamMapping("CLE", "CLE"),
    NFLverseTeamMapping("DAL", "DAL"),
    NFLverseTeamMapping("DEN", "DEN"),
    NFLverseTeamMapping("DET", "DET"),
    NFLverseTeamMapping("GB", "GB"),
    NFLverseTeamMapping("HOU", "HOU"),
    NFLverseTeamMapping("IND", "IND"),
    NFLverseTeamMapping("JAX", "JAX"),
    NFLverseTeamMapping("KC", "KC"),

    # nflverse uses LA for the Rams.
    NFLverseTeamMapping("LA", "LAR"),

    NFLverseTeamMapping("LAC", "LAC"),

    # Same Raiders franchise, two historical nflverse codes.
    NFLverseTeamMapping(
        "OAK",
        "LV",
        valid_to=date(2019, 12, 31),
        is_primary=False,
    ),
    NFLverseTeamMapping(
        "LV",
        "LV",
        valid_from=date(2020, 1, 1),
    ),

    NFLverseTeamMapping("MIA", "MIA"),
    NFLverseTeamMapping("MIN", "MIN"),
    NFLverseTeamMapping("NE", "NE"),
    NFLverseTeamMapping("NO", "NO"),
    NFLverseTeamMapping("NYG", "NYG"),
    NFLverseTeamMapping("NYJ", "NYJ"),
    NFLverseTeamMapping("PHI", "PHI"),
    NFLverseTeamMapping("PIT", "PIT"),
    NFLverseTeamMapping("SEA", "SEA"),
    NFLverseTeamMapping("SF", "SF"),
    NFLverseTeamMapping("TB", "TB"),
    NFLverseTeamMapping("TEN", "TEN"),
    NFLverseTeamMapping("WAS", "WAS"),
)