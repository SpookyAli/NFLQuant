from nfl_quant.features.venue_travel_context.repository import (
    LOAD_TARGET_GAMES_SQL,
    UPSERT_GAME_VENUE_SQL,
    UPSERT_TEAM_TRAVEL_SQL,
    build_anchor_map,
    build_venue_maps,
)


def test_target_query_has_frozen_population_contract() -> None:
    sql = " ".join(
        str(
            LOAD_TARGET_GAMES_SQL
        ).split()
    )

    assert (
        "g.season_phase IN ( 'regular', 'postseason' )"
        in sql
    )
    assert (
        "g.game_status IN ( 'final', 'scheduled' )"
        in sql
    )
    assert "r.stadium_id" in sql
    assert "game_result" not in sql
    assert "home_score" not in sql
    assert "away_score" not in sql

    assert "r.source_game_id" in sql

    assert (
        "LEFT JOIN core.game_venue_override AS o"
        in sql
    )

    assert (
        "o.venue_id AS override_venue_id"
        in sql
    )

    assert (
        "o.source_fingerprint AS override_source_fingerprint"
        in sql
    )


def test_game_venue_upsert_is_null_safe() -> None:
    sql = " ".join(
        str(
            UPSERT_GAME_VENUE_SQL
        ).split()
    )

    assert (
        "ON CONFLICT ( game_id, feature_version )"
        in sql
    )
    assert "IS DISTINCT FROM" in sql
    assert (
        "updated_at = CURRENT_TIMESTAMP"
        in sql
    )


def test_team_travel_upsert_is_null_safe() -> None:
    sql = " ".join(
        str(
            UPSERT_TEAM_TRAVEL_SQL
        ).split()
    )

    assert (
        "ON CONFLICT ( game_id, team_id, feature_version )"
        in sql
    )
    assert "IS DISTINCT FROM" in sql
    assert (
        "updated_at = CURRENT_TIMESTAMP"
        in sql
    )


def test_venue_maps_reject_duplicate_stadium_ids() -> None:
    venue = {
        "stadium_id": "DEN00",
        "venue_id": 1,
        "latitude": 1.0,
        "longitude": 2.0,
        "elevation_m": 3.0,
        "iana_timezone": "America/Denver",
        "country_code": "US",
        "source_fingerprint": "a" * 64,
    }

    try:
        build_venue_maps(
            [
                venue,
                dict(venue),
            ]
        )
    except ValueError as exc:
        assert (
            "Duplicate stadium_id mapping"
            in str(exc)
        )
    else:
        raise AssertionError(
            "Duplicate stadium mapping should fail"
        )


def test_anchor_map_rejects_duplicate_team_season() -> None:
    anchor = {
        "team_id": 1,
        "season": 2024,
        "venue_id": 10,
        "source_fingerprint": "a" * 64,
    }

    try:
        build_anchor_map(
            [
                anchor,
                dict(anchor),
            ]
        )
    except ValueError as exc:
        assert (
            "Duplicate team-season anchor"
            in str(exc)
        )
    else:
        raise AssertionError(
            "Duplicate team-season anchor should fail"
        )


def test_venue_maps_include_unmapped_canonical_venue_by_id() -> None:
    source_mapped = {
        "stadium_id": "DEN00",
        "venue_id": 10,
        "latitude": 39.7439402,
        "longitude": -105.0201065,
        "elevation_m": 1583.586238,
        "iana_timezone": "America/Denver",
        "country_code": "US",
        "source_fingerprint": "a" * 64,
    }

    supplemental = {
        "stadium_id": None,
        "venue_id": 40,
        "latitude": 53.36072,
        "longitude": -6.25172,
        "elevation_m": 8.0,
        "iana_timezone": "Europe/Dublin",
        "country_code": "IE",
        "source_fingerprint": "b" * 64,
    }

    (
        by_stadium_id,
        by_venue_id,
    ) = build_venue_maps(
        [
            source_mapped,
            supplemental,
        ]
    )

    assert set(
        by_stadium_id
    ) == {
        "DEN00",
    }

    assert set(
        by_venue_id
    ) == {
        10,
        40,
    }

    assert (
        by_venue_id[40]["stadium_id"]
        is None
    )