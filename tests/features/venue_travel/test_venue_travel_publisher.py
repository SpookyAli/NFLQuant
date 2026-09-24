from dataclasses import fields

from nfl_quant.features.venue_travel_context.publisher import (
    PublicationResult,
)


def test_publication_result_contract_is_frozen() -> None:
    assert tuple(
        field.name
        for field in fields(
            PublicationResult
        )
    ) == (
        "seasons",
        "target_games",
        "game_venue_rows",
        "team_travel_rows",
        "game_venue_rows_changed",
        "team_travel_rows_changed",
    )