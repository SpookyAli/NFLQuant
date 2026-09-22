"""Frozen geographic reference for Venue & Travel Context V1."""

from dataclasses import dataclass
from math import isfinite
from zoneinfo import ZoneInfo

from nfl_quant.ingestion.hashing import build_source_record_hash

REFERENCE_SOURCE = (
    "greerreNFL/Stadiums:data/stadiums.csv"
)

REFERENCE_VERSION = (
    "950a7cec2b577786189edfae9748a9bde58d7758"
)


@dataclass(frozen=True, slots=True)
class VenueReference:
    stadium_id: str
    canonical_name: str
    latitude: float
    longitude: float
    elevation_m: float
    iana_timezone: str
    country_code: str

    @property
    def source_fingerprint(self) -> str:
        return build_source_record_hash(
            {
                "stadium_id": self.stadium_id,
                "canonical_name": self.canonical_name,
                "latitude": self.latitude,
                "longitude": self.longitude,
                "elevation_m": self.elevation_m,
                "iana_timezone": self.iana_timezone,
                "country_code": self.country_code,
                "reference_source": REFERENCE_SOURCE,
                "reference_version": REFERENCE_VERSION,
            }
        )


VENUES = (
    VenueReference(
        "ATL97",
        "Mercedes-Benz Stadium",
        33.7555052,
        -84.4008484,
        307.3689347,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "BAL00",
        "M&T Bank Stadium",
        39.277958,
        -76.6227221,
        3.079367761,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "BOS00",
        "Gillette Stadium",
        42.0909217,
        -71.2643321,
        78.00606072,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "BUF00",
        "Highmark Stadium",
        42.7737531,
        -78.786954,
        218.2993413,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "CAR00",
        "Bank of America Stadium",
        35.2258152,
        -80.8528376,
        220.996142,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "CHI98",
        "Soldier Field",
        41.8624598,
        -87.6167762,
        177.3216557,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "CIN00",
        "Paycor Stadium",
        39.0954306,
        -84.5160435,
        146.4175612,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "CLE00",
        "Huntington Bank Field",
        41.5060371,
        -81.699586,
        177.3562525,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "DAL00",
        "AT&T Stadium",
        32.7479723,
        -97.0928461,
        242.5335228,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "DEN00",
        "Empower Field at Mile High",
        39.7439402,
        -105.0201065,
        1583.586238,
        "America/Denver",
        "US",
    ),
    VenueReference(
        "DET00",
        "Ford Field",
        42.3401334,
        -83.0456783,
        183.8274211,
        "America/Detroit",
        "US",
    ),
    VenueReference(
        "FRA00",
        "Deutsche Bank Park",
        50.0686586,
        8.6454228,
        109.635085,
        "Europe/Berlin",
        "DE",
    ),
    VenueReference(
        "GER00",
        "Allianz Arena",
        48.2188932,
        11.6247241,
        492.6049088,
        "Europe/Berlin",
        "DE",
    ),
    VenueReference(
        "GNB00",
        "Lambeau Field",
        44.5014769,
        -88.0621617,
        188.873969,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "HOU00",
        "NRG Stadium",
        29.6849239,
        -95.41082,
        15.24608393,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "IND00",
        "Lucas Oil Stadium",
        39.7602037,
        -86.1638068,
        216.36017,
        "America/Indiana/Indianapolis",
        "US",
    ),
    VenueReference(
        "JAX00",
        "EverBank Stadium",
        30.3239164,
        -81.6373486,
        1.493460515,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "KAN00",
        "GEHA Field at Arrowhead Stadium",
        39.0489275,
        -94.4839962,
        256.8486826,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "LAX01",
        "SoFi Stadium",
        33.953485,
        -118.3390307,
        36.95138076,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "LAX97",
        "StubHub Center",
        33.8643225,
        -118.2611153,
        14.5803592,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "LAX99",
        "Los Angeles Memorial Coliseum",
        34.0140427,
        -118.2878605,
        41.60136912,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "LON00",
        "Wembley Stadium",
        51.5559836,
        -0.2795903,
        45.40415808,
        "Europe/London",
        "GB",
    ),
    VenueReference(
        "LON02",
        "Tottenham Hotspur Stadium",
        51.6042151,
        -0.0662246,
        13.10424405,
        "Europe/London",
        "GB",
    ),
    VenueReference(
        "MEX00",
        "Estadio Azteca",
        19.3029718,
        -99.150481,
        2236.710848,
        "America/Mexico_City",
        "MX",
    ),
    VenueReference(
        "MIA00",
        "Hard Rock Stadium",
        25.9579623,
        -80.2388423,
        2.579987934,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "MIN01",
        "U.S. Bank Stadium",
        44.9736273,
        -93.2574111,
        260.7524089,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "NAS00",
        "Nissan Stadium",
        36.1664774,
        -86.7712938,
        121.0515084,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "NOR00",
        "Caesars Superdome",
        29.9511425,
        -90.0810779,
        0.5104131151,
        "America/Chicago",
        "US",
    ),
    VenueReference(
        "NYC01",
        "MetLife Stadium",
        40.813507465,
        -74.074342406,
        2.283823524,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "OAK00",
        "Oakland Coliseum",
        37.7516083,
        -122.2006038,
        0.02536833802,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "PHI00",
        "Lincoln Financial Field",
        39.9007914,
        -75.1674645,
        3.171409857,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "PHO00",
        "State Farm Stadium",
        33.5277555,
        -112.2625948,
        325.7411644,
        "America/Phoenix",
        "US",
    ),
    VenueReference(
        "PIT00",
        "Acrisure Stadium",
        40.4467883,
        -80.0157692,
        220.6110513,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "SAO00",
        "Arena Corinthians",
        -23.5453166,
        -46.4742288,
        781.2972798,
        "America/Sao_Paulo",
        "BR",
    ),
    VenueReference(
        "SEA00",
        "Lumen Field",
        47.5951513,
        -122.3316259,
        5.213504872,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "SFO01",
        "Levi's Stadium",
        37.4031837,
        -121.9698094,
        4.24801645,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "TAM00",
        "Raymond James Stadium",
        27.9759691,
        -82.503356,
        11.30653381,
        "America/New_York",
        "US",
    ),
    VenueReference(
        "VEG00",
        "Allegiant Stadium",
        36.0908515,
        -115.1833441,
        665.3660945,
        "America/Los_Angeles",
        "US",
    ),
    VenueReference(
        "WAS00",
        "Northwest Stadium",
        38.907703,
        -76.8645083,
        59.57306211,
        "America/New_York",
        "US",
    ),
)


VENUE_BY_STADIUM_ID = {
    venue.stadium_id: venue
    for venue in VENUES
}


def validate_reference_contract() -> None:
    if len(VENUES) != 39:
        raise ValueError(
            "Venue reference must contain exactly 39 venues"
        )

    if len(VENUE_BY_STADIUM_ID) != len(VENUES):
        raise ValueError(
            "Duplicate stadium_id in venue reference"
        )

    fingerprints: set[str] = set()

    for venue in VENUES:
        if not venue.stadium_id.strip():
            raise ValueError(
                "Venue stadium_id must be non-empty"
            )

        if not venue.canonical_name.strip():
            raise ValueError(
                f"{venue.stadium_id}: empty canonical name"
            )

        if (
            not isfinite(venue.latitude)
            or not -90.0 <= venue.latitude <= 90.0
        ):
            raise ValueError(
                f"{venue.stadium_id}: invalid latitude"
            )

        if (
            not isfinite(venue.longitude)
            or not -180.0 <= venue.longitude <= 180.0
        ):
            raise ValueError(
                f"{venue.stadium_id}: invalid longitude"
            )

        if not isfinite(venue.elevation_m):
            raise ValueError(
                f"{venue.stadium_id}: invalid elevation"
            )

        if (
            len(venue.country_code) != 2
            or venue.country_code
            != venue.country_code.upper()
        ):
            raise ValueError(
                f"{venue.stadium_id}: invalid country code"
            )

        ZoneInfo(venue.iana_timezone)

        if venue.source_fingerprint in fingerprints:
            raise ValueError(
                f"{venue.stadium_id}: duplicate fingerprint"
            )

        fingerprints.add(
            venue.source_fingerprint
        )