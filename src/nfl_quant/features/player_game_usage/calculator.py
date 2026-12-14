"""Pure descriptive calculations over one supplied player-game snapshot.

Inputs are resolved projections, not RAW snapshots or identity evidence. No
database, ingestion, canonical publication, rolling history or model is invoked.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from nfl_quant.features.player_game_usage.definitions import (
    IDENTITY_FIELDS,
    PLAYER_GAME_USAGE_VERSION,
    RATIO_METRICS,
    REQUIRED_FIELDS,
    STAT_FIELDS,
)
from nfl_quant.ingestion.nflverse.player_stats_contract import integer


def _validated(row: Mapping[str, Any]) -> dict[str, int]:
    if not isinstance(row, Mapping):
        raise ValueError("Each player-game row must be a mapping")
    missing = set(REQUIRED_FIELDS) - row.keys()
    if missing:
        raise ValueError(f"Missing required player-game fields: {sorted(missing)}")
    values = {name: integer(row[name], name, 1, 2**63 - 1) for name in IDENTITY_FIELDS}
    values.update(
        {
            name: integer(row[name], name, -(2**31) if name.endswith("yards") else 0, 2**31 - 1)
            for name in STAT_FIELDS
        }
    )
    return values


def calculate_player_game_usage(
    rows: Iterable[Mapping[str, Any]],
) -> list[dict[str, int | float | str | None]]:
    """Return new rows sorted by (game_id, player_id), rejecting duplicate grain.

    The caller supplies one selected version per player-game. Team, version or
    publication metadata never disambiguates duplicate player-game inputs.
    Undefined ratios are None; positive-denominator ratios are never clipped.
    """
    if isinstance(rows, (str, bytes, Mapping)) or not isinstance(rows, Iterable):
        raise ValueError("rows must be an iterable of player-game mappings")
    output = []
    seen = set()
    for row in rows:
        values = _validated(row)
        identity = (values["game_id"], values["player_id"])
        if identity in seen:
            raise ValueError(f"Duplicate player-game identity: {identity}")
        seen.add(identity)
        metrics = {
            "opportunities": values["targets"] + values["carries"],
            "touches": values["receptions"] + values["carries"],
            "scrimmage_yards": values["receiving_yards"] + values["rushing_yards"],
            "scrimmage_touchdowns": values["receiving_tds"] + values["rushing_tds"],
        }
        numerators = {**values, **metrics}
        metrics.update(
            {
                name: (
                    numerators[numerator] / numerators[denominator]
                    if numerators[denominator] != 0
                    else None
                )
                for name, (numerator, denominator) in RATIO_METRICS.items()
            }
        )
        output.append(
            {
                **{name: values[name] for name in IDENTITY_FIELDS},
                "feature_version": PLAYER_GAME_USAGE_VERSION,
                **{name: values[name] for name in STAT_FIELDS},
                **metrics,
            }
        )
    return sorted(output, key=lambda row: (row["game_id"], row["player_id"]))
