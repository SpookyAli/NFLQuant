"""Build canonical team-season home venue anchors."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from nfl_quant.features.venue_travel_context.definitions import (
    ANCHOR_DERIVATION_METHOD,
    semantic_hash,
)


def build_anchor_rows(
    source_rows: Sequence[Mapping[str, Any]],
    venue_ids: Mapping[str, int],
) -> list[dict[str, Any]]:
    """Build one physical home-venue anchor per team-season."""

    grouped: dict[
        tuple[int, int],
        list[Mapping[str, Any]],
    ] = defaultdict(list)

    for row in source_rows:
        season = int(row["season"])
        team_id = int(row["team_id"])

        stadium_id_value = row.get("stadium_id")

        if stadium_id_value is None:
            raise ValueError(
                f"{season}/{team_id}: missing stadium_id"
            )

        stadium_id = str(
            stadium_id_value
        ).strip()

        if not stadium_id:
            raise ValueError(
                f"{season}/{team_id}: empty stadium_id"
            )

        grouped[
            (season, team_id)
        ].append(row)

    result: list[dict[str, Any]] = []

    for (season, team_id), rows in sorted(
        grouped.items()
    ):
        game_ids = [
            int(row["game_id"])
            for row in rows
        ]

        if len(game_ids) != len(set(game_ids)):
            raise ValueError(
                f"{season}/{team_id}: "
                "duplicate canonical game evidence"
            )

        source_game_ids = [
            str(row["source_game_id"])
            for row in rows
        ]

        if len(source_game_ids) != len(
            set(source_game_ids)
        ):
            raise ValueError(
                f"{season}/{team_id}: "
                "duplicate source game evidence"
            )

        stadium_ids = {
            str(row["stadium_id"]).strip()
            for row in rows
        }

        if len(stadium_ids) != 1:
            raise ValueError(
                f"{season}/{team_id}: "
                "multiple physical stadium IDs: "
                f"{sorted(stadium_ids)}"
            )

        stadium_id = next(
            iter(stadium_ids)
        )

        venue_id = venue_ids.get(
            stadium_id
        )

        if venue_id is None:
            raise ValueError(
                f"{season}/{team_id}: "
                f"unmapped stadium_id {stadium_id}"
            )

        evidence = sorted(
            [
                [
                    int(row["game_id"]),
                    str(row["source_game_id"]),
                    stadium_id,
                ]
                for row in rows
            ]
        )

        anchor = {
            "team_id": team_id,
            "season": season,
            "venue_id": int(venue_id),
            "derivation_method": (
                ANCHOR_DERIVATION_METHOD
            ),
            "home_games_observed": len(rows),
        }

        anchor["source_fingerprint"] = (
            semantic_hash(
                {
                    **anchor,
                    "stadium_id": stadium_id,
                    "home_game_evidence": evidence,
                }
            )
        )

        result.append(anchor)

    return result