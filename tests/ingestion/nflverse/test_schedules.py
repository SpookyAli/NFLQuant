from datetime import UTC, datetime
from decimal import Decimal

from nfl_quant.ingestion.nflverse.repository import (
    INSERT_SCHEDULE_SQL,
)
from nfl_quant.ingestion.nflverse.schedules import (
    adapt_schedule_payload,
)


def test_schedule_adapter_maps_nflverse_fields() -> None:
    payload = {
        "game_id": "2018_01_ATL_PHI",
        "season": 2018,
        "game_type": "REG",
        "week": 1,
        "gameday": "2018-09-06",
        "gametime": "20:20",
        "away_team": "ATL",
        "away_score": 12,
        "home_team": "PHI",
        "home_score": 18,
        "stadium_id": "PHI00",
        "stadium": "Lincoln Financial Field",
        "location": "Home",
        "roof": "outdoors",
        "surface": "grass",
        "temp": 81,
        "wind": 8,
        "spread_line": 1.0,
        "total_line": 44.5,
        "away_moneyline": -104,
        "home_moneyline": -106,
        "away_spread_odds": -111,
        "home_spread_odds": 101,
        "under_odds": -101,
        "over_odds": -109,
        "away_qb_name": "Matt Ryan",
    }

    observed_at = datetime(
        2026,
        9,
        18,
        20,
        0,
        tzinfo=UTC,
    )

    record = adapt_schedule_payload(
        payload,
        observed_at=observed_at,
    )

    assert record["stadium_id"] == "PHI00"
    assert record["source_game_id"] == "2018_01_ATL_PHI"
    assert record["temperature"] == Decimal("81")
    assert record["spread_line"] == Decimal("1.0")
    assert record["total_line"] == Decimal("44.5")
    assert record["source_updated_at"] is None
    assert record["observed_at"] == observed_at

    assert (
        record["raw_payload"]["away_qb_name"]
        == "Matt Ryan"
    )

    assert len(record["source_record_hash"]) == 64

def test_schedule_insert_persists_stadium_id() -> None:
    sql = " ".join(
        str(INSERT_SCHEDULE_SQL).split()
    )

    assert (
        "away_score, stadium_id, stadium"
        in sql
    )
    assert (
        ":away_score, :stadium_id, :stadium"
        in sql
    )