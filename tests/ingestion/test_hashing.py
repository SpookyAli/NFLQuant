from nfl_quant.ingestion.hashing import (
    build_source_record_hash,
)


def test_hash_is_independent_of_mapping_order() -> None:
    first = {
        "game_id": "2018_01_ATL_PHI",
        "season": 2018,
    }

    second = {
        "season": 2018,
        "game_id": "2018_01_ATL_PHI",
    }

    assert (
        build_source_record_hash(first)
        == build_source_record_hash(second)
    )


def test_hash_changes_when_source_record_changes() -> None:
    first = {
        "game_id": "2018_01_ATL_PHI",
        "spread_line": 1.0,
    }

    second = {
        "game_id": "2018_01_ATL_PHI",
        "spread_line": 1.5,
    }

    assert (
        build_source_record_hash(first)
        != build_source_record_hash(second)
    )