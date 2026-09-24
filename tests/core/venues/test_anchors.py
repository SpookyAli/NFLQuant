import pytest

from nfl_quant.core.venues.anchors import (
    build_anchor_rows,
)


def row(
    game_id: int,
    *,
    stadium_id: str,
    stadium: str,
) -> dict:
    return {
        "game_id": game_id,
        "source_game_id": f"2020_{game_id}",
        "season": 2020,
        "team_id": 32,
        "stadium_id": stadium_id,
        "stadium": stadium,
    }


def test_seattle_rename_is_one_physical_anchor() -> None:
    rows = [
        row(
            1,
            stadium_id="SEA00",
            stadium="CenturyLink Field",
        ),
        row(
            2,
            stadium_id="SEA00",
            stadium="Lumen Field",
        ),
    ]

    result = build_anchor_rows(
        rows,
        {
            "SEA00": 100,
        },
    )

    assert len(result) == 1
    assert result[0]["venue_id"] == 100
    assert result[0]["home_games_observed"] == 2


def test_display_name_does_not_change_fingerprint() -> None:
    before = build_anchor_rows(
        [
            row(
                1,
                stadium_id="SEA00",
                stadium="CenturyLink Field",
            )
        ],
        {
            "SEA00": 100,
        },
    )

    after = build_anchor_rows(
        [
            row(
                1,
                stadium_id="SEA00",
                stadium="Lumen Field",
            )
        ],
        {
            "SEA00": 100,
        },
    )

    assert (
        before[0]["source_fingerprint"]
        == after[0]["source_fingerprint"]
    )


def test_multiple_physical_venues_fail() -> None:
    rows = [
        row(
            1,
            stadium_id="SEA00",
            stadium="Lumen Field",
        ),
        row(
            2,
            stadium_id="LAX01",
            stadium="SoFi Stadium",
        ),
    ]

    with pytest.raises(
        ValueError,
        match="multiple physical stadium IDs",
    ):
        build_anchor_rows(
            rows,
            {
                "SEA00": 100,
                "LAX01": 200,
            },
        )


def test_unmapped_venue_fails() -> None:
    with pytest.raises(
        ValueError,
        match="unmapped stadium_id",
    ):
        build_anchor_rows(
            [
                row(
                    1,
                    stadium_id="SEA00",
                    stadium="Lumen Field",
                )
            ],
            {},
        )


def test_duplicate_game_evidence_fails() -> None:
    duplicate = row(
        1,
        stadium_id="SEA00",
        stadium="Lumen Field",
    )

    with pytest.raises(
        ValueError,
        match="duplicate canonical game evidence",
    ):
        build_anchor_rows(
            [
                duplicate,
                dict(duplicate),
            ],
            {
                "SEA00": 100,
            },
        )