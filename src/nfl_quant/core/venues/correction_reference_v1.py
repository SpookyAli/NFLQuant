"""Frozen supplemental venue reference for Venue Correction V1."""

from dataclasses import dataclass
from math import isfinite
from zoneinfo import ZoneInfo

from nfl_quant.ingestion.hashing import build_source_record_hash


@dataclass(frozen=True, slots=True)
class CorrectionVenueReference:
    venue_key: str
    canonical_name: str
    latitude: float
    longitude: float
    elevation_m: float
    iana_timezone: str
    country_code: str
    reference_source: str
    reference_version: str
    reference_record_id: str

    @property
    def source_fingerprint(self) -> str:
        """Hash frozen geographic evidence, excluding internal identity."""

        return build_source_record_hash(
            {
                "canonical_name": self.canonical_name,
                "latitude": self.latitude,
                "longitude": self.longitude,
                "elevation_m": self.elevation_m,
                "iana_timezone": self.iana_timezone,
                "country_code": self.country_code,
                "reference_source": self.reference_source,
                "reference_version": self.reference_version,
                "reference_record_id": self.reference_record_id,
            }
        )


CORRECTION_VENUES = (
    CorrectionVenueReference(
        venue_key="venue_000040",
        canonical_name="Croke Park",
        latitude=53.36072,
        longitude=-6.25172,
        elevation_m=8.0,
        iana_timezone="Europe/Dublin",
        country_code="IE",
        reference_source="Mapcarta:18275694",
        reference_version="retrieved-2026-09-22",
        reference_record_id="18275694",
    ),
    CorrectionVenueReference(
        venue_key="venue_000041",
        canonical_name="Olympiastadion Berlin",
        latitude=52.514722,
        longitude=13.239444,
        elevation_m=66.0,
        iana_timezone="Europe/Berlin",
        country_code="DE",
        reference_source="Olympedia:venues/314",
        reference_version="retrieved-2026-09-22",
        reference_record_id="314",
    ),
    CorrectionVenueReference(
        venue_key="venue_000042",
        canonical_name="Santiago Bernabéu Stadium",
        latitude=40.45306,
        longitude=-3.68835,
        elevation_m=714.0,
        iana_timezone="Europe/Madrid",
        country_code="ES",
        reference_source=(
            "greerreNFL/Stadiums:data/stadiums.csv"
        ),
        reference_version=(
            "950a7cec2b577786189edfae9748a9bde58d7758"
        ),
        reference_record_id="MAD01",
    ),
)


CORRECTION_VENUE_BY_KEY = {
    venue.venue_key: venue
    for venue in CORRECTION_VENUES
}


def validate_correction_reference_contract() -> None:
    """Validate frozen supplemental canonical venues."""

    expected_keys = {
        "venue_000040",
        "venue_000041",
        "venue_000042",
    }

    if len(CORRECTION_VENUES) != 3:
        raise ValueError(
            "Venue Correction V1 must contain exactly "
            "three supplemental venues"
        )

    if set(CORRECTION_VENUE_BY_KEY) != expected_keys:
        raise ValueError(
            "Venue Correction V1 has unexpected venue keys"
        )

    fingerprints: set[str] = set()

    for venue in CORRECTION_VENUES:
        if (
            len(venue.venue_key) != 12
            or not venue.venue_key.startswith("venue_")
            or not venue.venue_key[6:].isdigit()
        ):
            raise ValueError(
                f"Invalid venue_key: {venue.venue_key!r}"
            )

        if not venue.canonical_name.strip():
            raise ValueError(
                f"{venue.venue_key}: empty canonical name"
            )

        if (
            not isfinite(venue.latitude)
            or not -90.0 <= venue.latitude <= 90.0
        ):
            raise ValueError(
                f"{venue.venue_key}: invalid latitude"
            )

        if (
            not isfinite(venue.longitude)
            or not -180.0 <= venue.longitude <= 180.0
        ):
            raise ValueError(
                f"{venue.venue_key}: invalid longitude"
            )

        if not isfinite(venue.elevation_m):
            raise ValueError(
                f"{venue.venue_key}: invalid elevation"
            )

        if (
            len(venue.country_code) != 2
            or venue.country_code
            != venue.country_code.upper()
        ):
            raise ValueError(
                f"{venue.venue_key}: invalid country code"
            )

        if not venue.reference_source.strip():
            raise ValueError(
                f"{venue.venue_key}: empty reference source"
            )

        if not venue.reference_version.strip():
            raise ValueError(
                f"{venue.venue_key}: empty reference version"
            )

        if not venue.reference_record_id.strip():
            raise ValueError(
                f"{venue.venue_key}: empty reference record ID"
            )

        ZoneInfo(
            venue.iana_timezone
        )

        if venue.source_fingerprint in fingerprints:
            raise ValueError(
                f"{venue.venue_key}: duplicate fingerprint"
            )

        fingerprints.add(
            venue.source_fingerprint
        )