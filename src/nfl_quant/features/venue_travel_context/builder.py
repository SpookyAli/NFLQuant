"""Pure builders for Venue & Travel Context V1."""

from collections.abc import Mapping, Sequence
from typing import Any

from nfl_quant.features.venue_travel_context.calculations import (
    haversine_km,
    timezone_shift_hours,
)
from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_VERSION,
    semantic_hash,
    utc,
)


def build_game_venue_row(
    game: Mapping[str, Any],
    venue: Mapping[str, Any],
    *,
    override_source_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Build one canonical game-level Venue Context row."""

    game_id = int(
        game["game_id"]
    )
    season = int(
        game["season"]
    )
    kickoff_at = utc(
        game["kickoff_at"]
    )

    stadium_value = game.get(
        "stadium_id"
    )

    stadium_id = (
        None
        if stadium_value is None
        else str(
            stadium_value
        ).strip()
        or None
    )

    venue_id = int(
        venue["venue_id"]
    )

    if override_source_fingerprint is None:
        if stadium_id is None:
            raise ValueError(
                f"Game {game_id}: missing stadium_id"
            )

        venue_stadium_value = venue.get(
            "stadium_id"
        )

        if venue_stadium_value is None:
            raise ValueError(
                f"Game {game_id}: venue has no "
                "source stadium mapping"
            )

        venue_stadium_id = str(
            venue_stadium_value
        ).strip()

        if not venue_stadium_id:
            raise ValueError(
                f"Game {game_id}: venue has empty "
                "source stadium mapping"
            )

        if venue_stadium_id != stadium_id:
            raise ValueError(
                f"Game {game_id}: venue mapping mismatch "
                f"{stadium_id} != {venue_stadium_id}"
            )

    else:
        override_source_fingerprint = str(
            override_source_fingerprint
        ).strip()

        if not override_source_fingerprint:
            raise ValueError(
                f"Game {game_id}: empty override "
                "source fingerprint"
            )

        override_venue_value = game.get(
            "override_venue_id"
        )

        if override_venue_value is None:
            raise ValueError(
                f"Game {game_id}: override fingerprint "
                "without override venue"
            )

        if int(
            override_venue_value
        ) != venue_id:
            raise ValueError(
                f"Game {game_id}: override venue mismatch"
            )

    venue_elevation_m = float(
        venue["elevation_m"]
    )

    country_code = str(
        venue["country_code"]
    ).strip().upper()

    if len(country_code) != 2:
        raise ValueError(
            f"Game {game_id}: invalid country code"
        )

    row = {
        "game_id": game_id,
        "season": season,
        "target_kickoff_at": kickoff_at,
        "feature_version": GAME_VENUE_VERSION,
        "venue_id": venue_id,
        "venue_elevation_m": venue_elevation_m,
        "international_venue_flag": (
            country_code != "US"
        ),
        "venue_source_fingerprint": str(
            venue["source_fingerprint"]
        ),
    }

    fingerprint_evidence = {
        **row,
        "stadium_id": stadium_id,
    }

    if override_source_fingerprint is not None:
        fingerprint_evidence[
            "override_source_fingerprint"
        ] = override_source_fingerprint

    row["source_fingerprint"] = (
        semantic_hash(
            fingerprint_evidence
        )
    )

    return row


def build_team_travel_rows(
    game: Mapping[str, Any],
    game_venue_row: Mapping[str, Any],
    *,
    venues_by_id: Mapping[
        int,
        Mapping[str, Any],
    ],
    anchors: Mapping[
        tuple[int, int],
        Mapping[str, Any],
    ],
) -> list[dict[str, Any]]:
    """Build exactly two team-game Travel Context rows."""

    game_id = int(
        game["game_id"]
    )
    season = int(
        game["season"]
    )
    kickoff_at = utc(
        game["kickoff_at"]
    )

    home_team_id = int(
        game["home_team_id"]
    )
    away_team_id = int(
        game["away_team_id"]
    )

    if home_team_id == away_team_id:
        raise ValueError(
            f"Game {game_id}: identical teams"
        )

    target_venue_id = int(
        game_venue_row["venue_id"]
    )

    target_venue = venues_by_id.get(
        target_venue_id
    )

    if target_venue is None:
        raise ValueError(
            f"Game {game_id}: target venue "
            f"{target_venue_id} not loaded"
        )

    rows: list[dict[str, Any]] = []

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
        anchor = anchors.get(
            (
                season,
                team_id,
            )
        )

        if anchor is None:
            raise ValueError(
                f"Game {game_id}/{team_id}: "
                "missing team-season venue anchor"
            )

        anchor_venue_id = int(
            anchor["venue_id"]
        )

        anchor_venue = venues_by_id.get(
            anchor_venue_id
        )

        if anchor_venue is None:
            raise ValueError(
                f"Game {game_id}/{team_id}: "
                f"anchor venue {anchor_venue_id} not loaded"
            )

        distance_km = haversine_km(
            float(
                anchor_venue["latitude"]
            ),
            float(
                anchor_venue["longitude"]
            ),
            float(
                target_venue["latitude"]
            ),
            float(
                target_venue["longitude"]
            ),
        )

        timezone_shift = (
            timezone_shift_hours(
                str(
                    anchor_venue[
                        "iana_timezone"
                    ]
                ),
                str(
                    target_venue[
                        "iana_timezone"
                    ]
                ),
                kickoff_at,
            )
        )

        row = {
            "game_id": game_id,
            "team_id": team_id,
            "opponent_team_id": (
                opponent_team_id
            ),
            "is_home": is_home,
            "season": season,
            "target_kickoff_at": kickoff_at,
            "feature_version": (
                TEAM_TRAVEL_VERSION
            ),
            "anchor_venue_id": (
                anchor_venue_id
            ),
            "target_venue_id": (
                target_venue_id
            ),
            "distance_from_home_anchor_km": (
                distance_km
            ),
            "timezone_shift_from_home_anchor_hours": (
                timezone_shift
            ),
            "absolute_timezone_shift_from_home_anchor_hours": abs(
                timezone_shift
            ),
            "anchor_source_fingerprint": str(
                anchor["source_fingerprint"]
            ),
            "game_venue_source_fingerprint": str(
                game_venue_row[
                    "source_fingerprint"
                ]
            ),
        }

        row["source_fingerprint"] = (
            semantic_hash(
                row
            )
        )

        rows.append(
            row
        )

    if len(rows) != 2:
        raise ValueError(
            f"Game {game_id}: expected two travel rows"
        )

    return rows


def build_rows(
    games: Sequence[Mapping[str, Any]],
    *,
    venues_by_stadium_id: Mapping[
        str,
        Mapping[str, Any],
    ],
    venues_by_id: Mapping[
        int,
        Mapping[str, Any],
    ],
    anchors: Mapping[
        tuple[int, int],
        Mapping[str, Any],
    ],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Build complete game and team-game Venue/Travel rows."""

    game_rows: list[dict[str, Any]] = []
    travel_rows: list[dict[str, Any]] = []

    game_ids: set[int] = set()

    for game in games:
        game_id = int(
            game["game_id"]
        )

        if game_id in game_ids:
            raise ValueError(
                f"Duplicate target game_id: {game_id}"
            )

        game_ids.add(
            game_id
        )

        override_venue_value = game.get(
            "override_venue_id"
        )

        override_source_fingerprint = None

        if override_venue_value is not None:
            override_venue_id = int(
                override_venue_value
            )

            venue = venues_by_id.get(
                override_venue_id
            )

            if venue is None:
                raise ValueError(
                    f"Game {game_id}: override venue "
                    f"{override_venue_id} not loaded"
                )

            fingerprint_value = game.get(
                "override_source_fingerprint"
            )

            if fingerprint_value is None:
                raise ValueError(
                    f"Game {game_id}: missing override "
                    "source fingerprint"
                )

            override_source_fingerprint = str(
                fingerprint_value
            ).strip()

            if not override_source_fingerprint:
                raise ValueError(
                    f"Game {game_id}: empty override "
                    "source fingerprint"
                )

        else:
            stadium_value = game.get(
                "stadium_id"
            )

            if stadium_value is None:
                raise ValueError(
                    f"Game {game_id}: missing stadium_id"
                )

            stadium_id = str(
                stadium_value
            ).strip()

            if not stadium_id:
                raise ValueError(
                    f"Game {game_id}: empty stadium_id"
                )

            venue = venues_by_stadium_id.get(
                stadium_id
            )

            if venue is None:
                raise ValueError(
                    f"Game {game_id}: unmapped stadium_id "
                    f"{stadium_id}"
                )

        game_venue_row = (
            build_game_venue_row(
                game,
                venue,
                override_source_fingerprint=(
                    override_source_fingerprint
                ),
            )
        )

        game_rows.append(
            game_venue_row
        )

        travel_rows.extend(
            build_team_travel_rows(
                game,
                game_venue_row,
                venues_by_id=venues_by_id,
                anchors=anchors,
            )
        )

    game_rows.sort(
        key=lambda row: (
            row["season"],
            row["target_kickoff_at"],
            row["game_id"],
        )
    )

    travel_rows.sort(
        key=lambda row: (
            row["season"],
            row["target_kickoff_at"],
            row["game_id"],
            not row["is_home"],
            row["team_id"],
        )
    )

    if len(travel_rows) != 2 * len(
        game_rows
    ):
        raise ValueError(
            "Travel output must contain exactly "
            "two rows per target game"
        )

    return (
        game_rows,
        travel_rows,
    )