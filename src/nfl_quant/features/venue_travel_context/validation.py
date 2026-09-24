"""Independent read-only validation for Venue & Travel Context V1."""

from collections import Counter
from datetime import UTC, datetime
from math import asin, cos, isclose, isfinite, radians, sin, sqrt
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import (
    normalize_seasons,
)
from nfl_quant.features.venue_travel_context.definitions import (
    EARTH_RADIUS_KM,
    GAME_VENUE_FIELDS,
    GAME_VENUE_KEY,
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_FIELDS,
    TEAM_TRAVEL_KEY,
    TEAM_TRAVEL_VERSION,
)
from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
)

EXPECTED_2025_OVERRIDE_VENUE_KEYS = {
    "2025_01_KC_LAC": "venue_000034",
    "2025_04_MIN_PIT": "venue_000040",
    "2025_05_MIN_CLE": "venue_000023",
    "2025_06_DEN_NYJ": "venue_000023",
    "2025_07_LA_JAX": "venue_000022",
    "2025_10_ATL_IND": "venue_000041",
    "2025_11_WAS_MIA": "venue_000042",
}

FIND_SOURCE_SQL = text(
    """
    SELECT source_id
    FROM meta.source
    WHERE source_code = 'nflverse'
    """
)


LOAD_VALIDATION_GAMES_SQL = text(
    """
    WITH ranked_raw AS (
        SELECT
            r.*,
            ROW_NUMBER() OVER (
                PARTITION BY
                    r.source_id,
                    r.source_game_id
                ORDER BY
                    r.observed_at DESC,
                    r.ingested_at DESC,
                    r.raw_schedule_id DESC
            ) AS row_number
        FROM raw.nflverse_schedule AS r
        WHERE r.source_id = :source_id
          AND r.season = :season
    )
    SELECT
        g.game_id,
        g.season,
        g.kickoff_at,
        g.home_team_id,
        g.away_team_id,
        g.neutral_site,
        r.source_game_id,
        r.stadium_id,
        o.venue_id AS override_venue_id,
        o.source_fingerprint
            AS override_source_fingerprint,
        ov.venue_key AS override_venue_key
    FROM ranked_raw AS r
    JOIN core.game_external_id AS e
      ON e.source_id = r.source_id
     AND e.external_id = r.source_game_id
    JOIN core.game AS g
      ON g.game_id = e.game_id
    LEFT JOIN core.game_venue_override AS o
      ON o.source_id = r.source_id
     AND o.source_game_id = r.source_game_id
    LEFT JOIN core.venue AS ov
      ON ov.venue_id = o.venue_id
    WHERE r.row_number = 1
      AND g.season = :season
      AND g.season_phase IN (
          'regular',
          'postseason'
      )
      AND g.game_status IN (
          'final',
          'scheduled'
      )
    ORDER BY
        g.kickoff_at,
        g.game_id
    """
)


LOAD_VALIDATION_VENUES_SQL = text(
    """
    SELECT
        e.external_id AS stadium_id,
        v.venue_id,
        v.venue_key,
        v.latitude,
        v.longitude,
        v.elevation_m,
        v.iana_timezone,
        v.country_code,
        v.source_fingerprint
    FROM core.venue AS v
    LEFT JOIN core.venue_external_id AS e
      ON e.venue_id = v.venue_id
     AND e.source_id = :source_id
    ORDER BY
        v.venue_id,
        e.external_id
    """
)


LOAD_VALIDATION_ANCHORS_SQL = text(
    """
    SELECT
        team_id,
        season,
        venue_id,
        source_fingerprint
    FROM core.team_season_venue_anchor
    WHERE season = :season
    ORDER BY team_id
    """
)


LOAD_GAME_VENUE_ROWS_SQL = text(
    """
    SELECT f.*
    FROM features.game_venue_context AS f
    JOIN core.game AS g
      ON g.game_id = f.game_id
    WHERE f.feature_version = :version
      AND (
          f.season = :season
          OR g.season = :season
      )
    ORDER BY
        f.target_kickoff_at,
        f.game_id
    """
)


LOAD_TEAM_TRAVEL_ROWS_SQL = text(
    """
    SELECT f.*
    FROM features.team_game_travel_context AS f
    JOIN core.game AS g
      ON g.game_id = f.game_id
    WHERE f.feature_version = :version
      AND (
          f.season = :season
          OR g.season = :season
      )
    ORDER BY
        f.target_kickoff_at,
        f.game_id,
        f.is_home DESC,
        f.team_id
    """
)


def _utc(
    value: datetime,
) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.utcoffset() is None
    ):
        raise ValueError(
            "timestamp must be timezone-aware"
        )

    return value.astimezone(
        UTC
    )


def _haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Independent great-circle implementation."""

    coordinates = (
        latitude_a,
        longitude_a,
        latitude_b,
        longitude_b,
    )

    if not all(
        isfinite(float(value))
        for value in coordinates
    ):
        raise ValueError(
            "non-finite venue coordinate"
        )

    lat_a = radians(
        float(latitude_a)
    )
    lon_a = radians(
        float(longitude_a)
    )
    lat_b = radians(
        float(latitude_b)
    )
    lon_b = radians(
        float(longitude_b)
    )

    delta_lat = lat_b - lat_a
    delta_lon = lon_b - lon_a

    haversine = (
        sin(
            delta_lat / 2.0
        )
        ** 2
        + cos(lat_a)
        * cos(lat_b)
        * sin(
            delta_lon / 2.0
        )
        ** 2
    )

    haversine = min(
        1.0,
        max(
            0.0,
            haversine,
        ),
    )

    return (
        2.0
        * EARTH_RADIUS_KM
        * asin(
            sqrt(
                haversine
            )
        )
    )


def _timezone_shift_hours(
    anchor_timezone: str,
    target_timezone: str,
    kickoff_at: datetime,
) -> float:
    """Independently evaluate both offsets at the same instant."""

    instant = _utc(
        kickoff_at
    )

    anchor_offset = instant.astimezone(
        ZoneInfo(
            anchor_timezone
        )
    ).utcoffset()

    target_offset = instant.astimezone(
        ZoneInfo(
            target_timezone
        )
    ).utcoffset()

    if (
        anchor_offset is None
        or target_offset is None
    ):
        raise ValueError(
            "timezone produced no UTC offset"
        )

    return (
        target_offset.total_seconds()
        - anchor_offset.total_seconds()
    ) / 3600.0


def _same_value(
    actual,
    expected,
) -> bool:
    if isinstance(
        expected,
        float,
    ):
        return (
            isinstance(
                actual,
                (int, float),
            )
            and isclose(
                float(actual),
                expected,
                rel_tol=1e-12,
                abs_tol=1e-9,
            )
        )

    if isinstance(
        expected,
        datetime,
    ):
        try:
            return _utc(
                actual
            ) == _utc(
                expected
            )
        except ValueError:
            return False

    return actual == expected


def _snapshot(
    game_rows,
    travel_rows,
) -> dict:
    return {
        "game_venue": {
            ":".join(
                str(row[field])
                for field in GAME_VENUE_KEY
            ): {
                "source_fingerprint": (
                    row["source_fingerprint"]
                ),
                "created_at": (
                    _utc(
                        row["created_at"]
                    ).isoformat()
                    if row.get(
                        "created_at"
                    )
                    else None
                ),
                "updated_at": (
                    _utc(
                        row["updated_at"]
                    ).isoformat()
                    if row.get(
                        "updated_at"
                    )
                    else None
                ),
            }
            for row in game_rows
        },
        "team_travel": {
            ":".join(
                str(row[field])
                for field in TEAM_TRAVEL_KEY
            ): {
                "source_fingerprint": (
                    row["source_fingerprint"]
                ),
                "created_at": (
                    _utc(
                        row["created_at"]
                    ).isoformat()
                    if row.get(
                        "created_at"
                    )
                    else None
                ),
                "updated_at": (
                    _utc(
                        row["updated_at"]
                    ).isoformat()
                    if row.get(
                        "updated_at"
                    )
                    else None
                ),
            }
            for row in travel_rows
        },
    }


def validate_rows(
    games,
    venues,
    anchors,
    game_rows,
    travel_rows,
    *,
    baseline=None,
    expected_override_map=None,
) -> dict:
    """Validate one complete season without calling production builders."""

    violations: list[str] = []

    def check(
        condition: bool,
        message: str,
    ) -> None:
        if not condition:
            violations.append(
                message
            )

    venues_by_stadium_id = {}
    venues_by_id = {}

    for venue in venues:
        venue_id = int(venue["venue_id"])

        existing = venues_by_id.get(venue_id)

        if existing is not None:
            comparable_fields = (
                "latitude",
                "longitude",
                "elevation_m",
                "iana_timezone",
                "country_code",
                "source_fingerprint",
            )

            check(
                all(existing[field] == venue[field] for field in comparable_fields),
                f"population: inconsistent canonical venue {venue_id}",
            )

        venues_by_id[venue_id] = venue

        stadium_value = venue.get("stadium_id")

        if stadium_value is None:
            continue

        stadium_id = str(stadium_value).strip()

        if not stadium_id:
            continue

        check(
            stadium_id not in venues_by_stadium_id,
            f"population: duplicate stadium mapping {stadium_id}",
        )

        venues_by_stadium_id[stadium_id] = venue

    anchors_by_team = {}

    for anchor in anchors:
        key = (
            int(
                anchor["season"]
            ),
            int(
                anchor["team_id"]
            ),
        )

        check(
            key not in anchors_by_team,
            "population: duplicate team-season anchor "
            f"{key}",
        )

        anchors_by_team[
            key
        ] = anchor

    expected_game = {}
    expected_travel = {}
    neutral_by_game = {}

    observed_override_map = {}

    for game in games:
        override_venue_value = game.get(
            "override_venue_id"
        )

        if override_venue_value is None:
            continue

        source_game_id = str(
            game[
                "source_game_id"
            ]
        )

        override_venue_key = game.get(
            "override_venue_key"
        )

        check(
            override_venue_key is not None,
            "override: game "
            f"{source_game_id}: "
            "missing canonical venue key",
        )

        if override_venue_key is not None:
            observed_override_map[
                source_game_id
            ] = str(
                override_venue_key
            )

    if expected_override_map is not None:
        check(
            observed_override_map
            == expected_override_map,
            "override: frozen source-game venue "
            "mapping mismatch",
        )

    for game in games:
        game_id = int(
            game["game_id"]
        )
        season = int(
            game["season"]
        )
        kickoff_at = _utc(
            game["kickoff_at"]
        )

        neutral_by_game[
            game_id
        ] = bool(
            game["neutral_site"]
        )

        stadium_value = game.get("stadium_id")

        stadium_id = None if stadium_value is None else str(stadium_value).strip() or None

        override_venue_value = game.get("override_venue_id")

        override_source_fingerprint = None

        if override_venue_value is not None:
            override_venue_id = int(override_venue_value)

            venue = venues_by_id.get(override_venue_id)

            if venue is None:
                violations.append(
                    f"population: game {game_id}: override venue {override_venue_id} not loaded"
                )
                continue

            fingerprint_value = game.get("override_source_fingerprint")

            if fingerprint_value is None:
                violations.append(f"override: game {game_id}: missing override fingerprint")
                continue

            override_source_fingerprint = str(fingerprint_value).strip()

            if not override_source_fingerprint:
                violations.append(f"override: game {game_id}: empty override fingerprint")
                continue

        else:
            if stadium_id is None:
                violations.append(f"population: game {game_id}: missing stadium_id")
                continue

            venue = venues_by_stadium_id.get(stadium_id)

            if venue is None:
                violations.append(f"population: game {game_id}: unmapped stadium_id {stadium_id}")
                continue

        venue_id = int(venue["venue_id"])

        game_row = {
            "game_id": game_id,
            "season": season,
            "target_kickoff_at": kickoff_at,
            "feature_version": (
                GAME_VENUE_VERSION
            ),
            "venue_id": venue_id,
            "venue_elevation_m": float(
                venue[
                    "elevation_m"
                ]
            ),
            "international_venue_flag": (
                str(
                    venue[
                        "country_code"
                    ]
                ).upper()
                != "US"
            ),
            "venue_source_fingerprint": (
                venue[
                    "source_fingerprint"
                ]
            ),
        }

        fingerprint_evidence = {
            **game_row,
            "stadium_id": stadium_id,
        }

        if override_source_fingerprint is not None:
            fingerprint_evidence["override_source_fingerprint"] = override_source_fingerprint

        game_row["source_fingerprint"] = build_source_record_hash(fingerprint_evidence)

        game_key = tuple(
            game_row[field]
            for field in GAME_VENUE_KEY
        )

        expected_game[
            game_key
        ] = game_row

        home_team_id = int(
            game["home_team_id"]
        )
        away_team_id = int(
            game["away_team_id"]
        )

        for (
            is_home,
            team_id,
            opponent_team_id,
        ) in (
            (
                True,
                home_team_id,
                away_team_id,
            ),
            (
                False,
                away_team_id,
                home_team_id,
            ),
        ):
            anchor = anchors_by_team.get(
                (
                    season,
                    team_id,
                )
            )

            if anchor is None:
                violations.append(
                    f"population: game {game_id}/{team_id}: "
                    "missing anchor"
                )
                continue

            anchor_venue_id = int(
                anchor[
                    "venue_id"
                ]
            )

            anchor_venue = venues_by_id.get(
                anchor_venue_id
            )

            if anchor_venue is None:
                violations.append(
                    f"population: game {game_id}/{team_id}: "
                    "missing anchor venue"
                )
                continue

            distance = _haversine_km(
                float(
                    anchor_venue[
                        "latitude"
                    ]
                ),
                float(
                    anchor_venue[
                        "longitude"
                    ]
                ),
                float(
                    venue[
                        "latitude"
                    ]
                ),
                float(
                    venue[
                        "longitude"
                    ]
                ),
            )

            timezone_shift = (
                _timezone_shift_hours(
                    str(
                        anchor_venue[
                            "iana_timezone"
                        ]
                    ),
                    str(
                        venue[
                            "iana_timezone"
                        ]
                    ),
                    kickoff_at,
                )
            )

            travel_row = {
                "game_id": game_id,
                "team_id": team_id,
                "opponent_team_id": (
                    opponent_team_id
                ),
                "is_home": is_home,
                "season": season,
                "target_kickoff_at": (
                    kickoff_at
                ),
                "feature_version": (
                    TEAM_TRAVEL_VERSION
                ),
                "anchor_venue_id": (
                    anchor_venue_id
                ),
                "target_venue_id": (
                    venue_id
                ),
                "distance_from_home_anchor_km": (
                    distance
                ),
                "timezone_shift_from_home_anchor_hours": (
                    timezone_shift
                ),
                "absolute_timezone_shift_from_home_anchor_hours": abs(
                    timezone_shift
                ),
                "anchor_source_fingerprint": (
                    anchor[
                        "source_fingerprint"
                    ]
                ),
                "game_venue_source_fingerprint": (
                    game_row[
                        "source_fingerprint"
                    ]
                ),
            }

            travel_row[
                "source_fingerprint"
            ] = build_source_record_hash(
                travel_row
            )

            travel_key = tuple(
                travel_row[field]
                for field in TEAM_TRAVEL_KEY
            )

            expected_travel[
                travel_key
            ] = travel_row

    actual_game_keys = [
        tuple(
            row[field]
            for field in GAME_VENUE_KEY
        )
        for row in game_rows
    ]

    actual_travel_keys = [
        tuple(
            row[field]
            for field in TEAM_TRAVEL_KEY
        )
        for row in travel_rows
    ]

    check(
        len(
            actual_game_keys
        )
        == len(
            set(
                actual_game_keys
            )
        ),
        "population: duplicate stored Game Venue keys",
    )

    check(
        len(
            actual_travel_keys
        )
        == len(
            set(
                actual_travel_keys
            )
        ),
        "population: duplicate stored Team Travel keys",
    )

    check(
        set(
            actual_game_keys
        )
        == set(
            expected_game
        ),
        "population: Game Venue target population mismatch",
    )

    check(
        set(
            actual_travel_keys
        )
        == set(
            expected_travel
        ),
        "population: Team Travel target population mismatch",
    )

    for game in games:
        game_id = int(
            game["game_id"]
        )

        check(
            sum(
                row[
                    "game_id"
                ]
                == game_id
                for row in game_rows
            )
            == 1,
            f"population: game {game_id}: "
            "expected exactly one Game Venue row",
        )

        check(
            sum(
                row[
                    "game_id"
                ]
                == game_id
                for row in travel_rows
            )
            == 2,
            f"population: game {game_id}: "
            "expected exactly two Team Travel rows",
        )

    for row in game_rows:
        key = tuple(
            row[field]
            for field in GAME_VENUE_KEY
        )

        reference = expected_game.get(
            key
        )

        if reference is None:
            continue

        for field in GAME_VENUE_FIELDS:
            check(
                _same_value(
                    row.get(
                        field
                    ),
                    reference[
                        field
                    ],
                ),
                (
                    "fingerprint: "
                    if field
                    == "source_fingerprint"
                    else "row: "
                )
                + f"{key}: wrong {field}",
            )

    for row in travel_rows:
        key = tuple(
            row[field]
            for field in TEAM_TRAVEL_KEY
        )

        reference = expected_travel.get(
            key
        )

        if reference is None:
            continue

        for field in TEAM_TRAVEL_FIELDS:
            check(
                _same_value(
                    row.get(
                        field
                    ),
                    reference[
                        field
                    ],
                ),
                (
                    "fingerprint: "
                    if field
                    == "source_fingerprint"
                    else "row: "
                )
                + f"{key}: wrong {field}",
            )

        check(
            _same_value(
                row[
                    "absolute_timezone_shift_from_home_anchor_hours"
                ],
                abs(
                    float(
                        row[
                            "timezone_shift_from_home_anchor_hours"
                        ]
                    )
                ),
            ),
            f"row: {key}: absolute timezone shift mismatch",
        )

        if (
            row["is_home"] is True
            and not neutral_by_game.get(
                int(
                    row["game_id"]
                ),
                False,
            )
        ):
            check(
                isclose(
                    float(
                        row[
                            "distance_from_home_anchor_km"
                        ]
                    ),
                    0.0,
                    abs_tol=1e-9,
                ),
                f"geometry: {key}: "
                "non-neutral home team has non-zero travel",
            )

            check(
                int(
                    row[
                        "anchor_venue_id"
                    ]
                )
                == int(
                    row[
                        "target_venue_id"
                    ]
                ),
                f"geometry: {key}: "
                "non-neutral home venue differs from anchor",
            )

    current = _snapshot(
        game_rows,
        travel_rows,
    )

    if baseline is not None:
        for group in (
            "game_venue",
            "team_travel",
        ):
            old_rows = baseline.get(
                group,
                {}
            )

            for key, old in old_rows.items():
                new = current[
                    group
                ].get(
                    key
                )

                if (
                    new is not None
                    and new[
                        "source_fingerprint"
                    ]
                    == old[
                        "source_fingerprint"
                    ]
                ):
                    check(
                        new == old,
                        "idempotence: unchanged semantic row "
                        f"persistence clocks changed: "
                        f"{group}/{key}",
                    )

    distances = [
        float(
            row[
                "distance_from_home_anchor_km"
            ]
        )
        for row in travel_rows
        if isinstance(
            row.get(
                "distance_from_home_anchor_km"
            ),
            (int, float),
        )
        and isfinite(
            float(
                row[
                    "distance_from_home_anchor_km"
                ]
            )
        )
    ]

    timezone_distribution = Counter(
        float(
            row[
                "timezone_shift_from_home_anchor_hours"
            ]
        )
        for row in travel_rows
    )

    return {
        "game_venue_version": (GAME_VENUE_VERSION),
        "team_travel_version": (TEAM_TRAVEL_VERSION),
        "target_games": len(games),
        "expected_game_venue_rows": len(expected_game),
        "game_venue_rows": len(game_rows),
        "expected_team_travel_rows": len(expected_travel),
        "team_travel_rows": len(travel_rows),
        "neutral_site_games": sum(bool(game["neutral_site"]) for game in games),
        "international_games": sum(
            row.get("international_venue_flag") is True for row in game_rows
        ),
        "nonzero_home_travel_rows": sum(
            row.get("is_home") is True and float(row["distance_from_home_anchor_km"]) > 1e-9
            for row in travel_rows
        ),
        "distance_km": {
            "min": (min(distances) if distances else None),
            "median": (median(distances) if distances else None),
            "max": (max(distances) if distances else None),
        },
        "timezone_shift_distribution": dict(sorted(timezone_distribution.items())),
        "population_violations": sum(
            violation.startswith("population:") for violation in violations
        ),
        "geometry_violations": sum(violation.startswith("geometry:") for violation in violations),
        "fingerprint_violations": sum(
            violation.startswith("fingerprint:") for violation in violations
        ),
        "override_games": len(observed_override_map),
        "override_violations": sum(violation.startswith("override:") for violation in violations),
        "idempotence_violations": sum(
            violation.startswith("idempotence:") for violation in violations
        ),
        "idempotence_baseline_checked": (baseline is not None),
        "violations": violations,
        "snapshot": current,
    }


def validate_venue_travel_context(
    engine,
    seasons,
    *,
    baseline=None,
) -> dict:
    """Validate Venue & Travel V1 under read-only repeatable-read."""

    reports = {}

    for season in normalize_seasons(
        seasons
    ):
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            with connection.begin():
                connection.execute(
                    text(
                        "SET TRANSACTION READ ONLY"
                    )
                )

                source_id = connection.execute(
                    FIND_SOURCE_SQL
                ).scalar_one()

                games = [
                    dict(row)
                    for row in connection.execute(
                        LOAD_VALIDATION_GAMES_SQL,
                        {
                            "source_id": source_id,
                            "season": season,
                        },
                    ).mappings()
                ]

                venues = [
                    dict(row)
                    for row in connection.execute(
                        LOAD_VALIDATION_VENUES_SQL,
                        {
                            "source_id": source_id,
                        },
                    ).mappings()
                ]

                anchors = [
                    dict(row)
                    for row in connection.execute(
                        LOAD_VALIDATION_ANCHORS_SQL,
                        {
                            "season": season,
                        },
                    ).mappings()
                ]

                game_rows = [
                    dict(row)
                    for row in connection.execute(
                        LOAD_GAME_VENUE_ROWS_SQL,
                        {
                            "season": season,
                            "version": (
                                GAME_VENUE_VERSION
                            ),
                        },
                    ).mappings()
                ]

                travel_rows = [
                    dict(row)
                    for row in connection.execute(
                        LOAD_TEAM_TRAVEL_ROWS_SQL,
                        {
                            "season": season,
                            "version": (
                                TEAM_TRAVEL_VERSION
                            ),
                        },
                    ).mappings()
                ]

                season_baseline = (
                    baseline.get(
                        str(
                            season
                        ),
                        {},
                    ).get(
                        "snapshot"
                    )
                    if baseline is not None
                    else None
                )

                expected_override_map = (
                    EXPECTED_2025_OVERRIDE_VENUE_KEYS
                    if season == 2025
                    else {}
                )

                reports[
                    str(
                        season
                    )
                ] = validate_rows(
                    games,
                    venues,
                    anchors,
                    game_rows,
                    travel_rows,
                    baseline=season_baseline,
                    expected_override_map=(
                        expected_override_map
                    ),
                )

    return reports