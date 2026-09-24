from nfl_quant.core.venues.anchor_repository import (
    LOAD_ANCHOR_SOURCE_ROWS_SQL,
    UPSERT_ANCHOR_SQL,
)


def test_anchor_source_query_is_pregame_safe() -> None:
    sql = " ".join(
        str(
            LOAD_ANCHOR_SOURCE_ROWS_SQL
        ).split()
    )

    assert (
        "g.season_phase = 'regular'"
        in sql
    )
    assert "g.neutral_site IS FALSE" in sql
    assert "r.location = 'Home'" in sql
    assert "g.game_status <> 'cancelled'" in sql
    assert "game_result" not in sql


def test_anchor_upsert_is_semantically_idempotent() -> None:
    sql = " ".join(
        str(UPSERT_ANCHOR_SQL).split()
    )

    assert (
        "ON CONFLICT (team_id, season)"
        in sql
    )
    assert "IS DISTINCT FROM" in sql
    assert (
        "updated_at = CURRENT_TIMESTAMP"
        in sql
    )