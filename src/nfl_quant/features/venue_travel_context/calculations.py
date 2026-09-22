"""Deterministic Venue & Travel Context V1 calculations."""

from datetime import datetime
from math import asin, cos, isfinite, radians, sin, sqrt
from zoneinfo import ZoneInfo

from nfl_quant.features.venue_travel_context.definitions import (
    EARTH_RADIUS_KM,
    utc,
)


def _coordinate(
    value: float,
    *,
    minimum: float,
    maximum: float,
    label: str,
) -> float:
    result = float(value)

    if (
        not isfinite(result)
        or result < minimum
        or result > maximum
    ):
        raise ValueError(
            f"Invalid {label}: {value!r}"
        )

    return result


def haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Return great-circle distance in kilometers."""

    lat_a = radians(
        _coordinate(
            latitude_a,
            minimum=-90.0,
            maximum=90.0,
            label="latitude_a",
        )
    )
    lon_a = radians(
        _coordinate(
            longitude_a,
            minimum=-180.0,
            maximum=180.0,
            label="longitude_a",
        )
    )
    lat_b = radians(
        _coordinate(
            latitude_b,
            minimum=-90.0,
            maximum=90.0,
            label="latitude_b",
        )
    )
    lon_b = radians(
        _coordinate(
            longitude_b,
            minimum=-180.0,
            maximum=180.0,
            label="longitude_b",
        )
    )

    delta_lat = lat_b - lat_a
    delta_lon = lon_b - lon_a

    a = (
        sin(delta_lat / 2.0) ** 2
        + cos(lat_a)
        * cos(lat_b)
        * sin(delta_lon / 2.0) ** 2
    )

    # Protect asin/sqrt from tiny floating-point excursions.
    a = min(
        1.0,
        max(
            0.0,
            a,
        ),
    )

    return (
        2.0
        * EARTH_RADIUS_KM
        * asin(
            sqrt(a)
        )
    )


def utc_offset_hours(
    timezone_name: str,
    instant: datetime,
) -> float:
    """Return one IANA timezone UTC offset at an instant."""

    timestamp = utc(
        instant
    )

    local_timestamp = timestamp.astimezone(
        ZoneInfo(timezone_name)
    )

    offset = local_timestamp.utcoffset()

    if offset is None:
        raise ValueError(
            "Timezone produced no UTC offset: "
            f"{timezone_name}"
        )

    return (
        offset.total_seconds()
        / 3600.0
    )


def timezone_shift_hours(
    anchor_timezone: str,
    target_timezone: str,
    instant: datetime,
) -> float:
    """Return target UTC offset minus anchor UTC offset."""

    return (
        utc_offset_hours(
            target_timezone,
            instant,
        )
        - utc_offset_hours(
            anchor_timezone,
            instant,
        )
    )