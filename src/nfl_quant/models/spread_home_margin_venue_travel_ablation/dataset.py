"""Read-only Venue & Travel Context join for the frozen spread ablation."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from math import isclose
from numbers import Integral, Real
from typing import Any

import numpy as np
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_PREDICTORS,
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_PREDICTORS,
    TEAM_TRAVEL_VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
)
from nfl_quant.models.spread_home_margin.dataset import (
    feature_array,
    prepare_training_rows,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    EXPERIMENT_VERSION,
    VENUE_TRAVEL_COLUMNS,
    validate_feature_contract,
)

LOAD_GAME_VENUE_CONTEXT_SQL = text(
    """
    SELECT v.*
    FROM features.game_venue_context AS v
    JOIN models.game_feature_matrix AS m
      ON m.game_id = v.game_id
    WHERE m.matrix_version = :matrix_version
      AND m.season IN :seasons
      AND m.game_status = 'final'
      AND m.target_home_margin IS NOT NULL
      AND v.feature_version = :game_venue_version
    ORDER BY
        v.game_id
    """
).bindparams(
    bindparam(
        "seasons",
        expanding=True,
    )
)


LOAD_TEAM_TRAVEL_CONTEXT_SQL = text(
    """
    SELECT t.*
    FROM features.team_game_travel_context AS t
    JOIN models.game_feature_matrix AS m
      ON m.game_id = t.game_id
    WHERE m.matrix_version = :matrix_version
      AND m.season IN :seasons
      AND m.game_status = 'final'
      AND m.target_home_margin IS NOT NULL
      AND t.feature_version = :team_travel_version
    ORDER BY
        t.game_id,
        t.is_home DESC,
        t.team_id
    """
).bindparams(
    bindparam(
        "seasons",
        expanding=True,
    )
)


def load_game_venue_rows(
    connection: Connection,
    seasons: Sequence[int],
) -> list[dict[str, Any]]:
    """Load Game Venue Context V1 paired to the frozen labeled matrix."""

    rows = (
        connection.execute(
            LOAD_GAME_VENUE_CONTEXT_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(
                    seasons
                ),
                "game_venue_version": GAME_VENUE_VERSION,
            },
        )
        .mappings()
        .all()
    )

    return [
        dict(row)
        for row in rows
    ]


def load_team_travel_rows(
    connection: Connection,
    seasons: Sequence[int],
) -> list[dict[str, Any]]:
    """Load Team Travel Context V1 paired to the frozen labeled matrix."""

    rows = (
        connection.execute(
            LOAD_TEAM_TRAVEL_CONTEXT_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(
                    seasons
                ),
                "team_travel_version": TEAM_TRAVEL_VERSION,
            },
        )
        .mappings()
        .all()
    )

    return [
        dict(row)
        for row in rows
    ]


def _finite_real(
    value: Any,
) -> bool:
    if isinstance(
        value,
        (bool, np.bool_),
    ):
        return False

    if not isinstance(
        value,
        Real,
    ):
        return False

    try:
        return bool(
            np.isfinite(
                float(
                    value
                )
            )
        )
    except (
        OverflowError,
        ValueError,
    ):
        return False


def _boolean(
    value: Any,
) -> bool:
    return isinstance(
        value,
        (bool, np.bool_),
    )


def _positive_integral(
    value: Any,
) -> bool:
    return (
        not isinstance(
            value,
            (bool, np.bool_),
        )
        and isinstance(
            value,
            Integral,
        )
        and int(
            value
        )
        > 0
    )


def _nonempty(
    value: Any,
) -> bool:
    return (
        isinstance(
            value,
            str,
        )
        and bool(
            value.strip()
        )
    )


def _validate_target_kickoff(
    game: Mapping[str, Any],
    row: Mapping[str, Any],
    *,
    label: str,
) -> None:
    game_id = int(
        game["game_id"]
    )

    target_kickoff = row.get(
        "target_kickoff_at"
    )

    if (
        not isinstance(
            target_kickoff,
            datetime,
        )
        or target_kickoff.utcoffset()
        is None
        or target_kickoff
        != game["kickoff_at"]
    ):
        raise ValueError(
            f"Game {game_id}: "
            f"{label} target kickoff mismatch"
        )


def _validate_game_venue_semantics(
    game: Mapping[str, Any],
    row: Mapping[str, Any],
) -> None:
    game_id = int(
        game["game_id"]
    )

    _validate_target_kickoff(
        game,
        row,
        label="Game Venue",
    )

    if (
        row.get(
            "feature_version"
        )
        != GAME_VENUE_VERSION
        or int(
            row["season"]
        )
        != int(
            game["season"]
        )
    ):
        raise ValueError(
            f"Game {game_id}: "
            "Game Venue version/season mismatch"
        )

    if not _positive_integral(
        row.get(
            "venue_id"
        )
    ):
        raise ValueError(
            f"Game {game_id}: "
            "invalid Game Venue venue_id"
        )

    elevation = row.get(
        "venue_elevation_m"
    )

    if not _finite_real(
        elevation
    ):
        raise ValueError(
            f"Game {game_id}: "
            "invalid venue elevation"
        )

    if not _boolean(
        row.get(
            "international_venue_flag"
        )
    ):
        raise ValueError(
            f"Game {game_id}: "
            "international venue flag must be boolean"
        )

    for field in (
        "venue_source_fingerprint",
        "source_fingerprint",
    ):
        if not _nonempty(
            row.get(
                field
            )
        ):
            raise ValueError(
                f"Game {game_id}: "
                f"missing Game Venue {field}"
            )


def _validate_team_travel_semantics(
    game: Mapping[str, Any],
    game_venue: Mapping[str, Any],
    row: Mapping[str, Any],
    *,
    side: str,
) -> None:
    game_id = int(
        game["game_id"]
    )

    _validate_target_kickoff(
        game,
        row,
        label=f"{side} Team Travel",
    )

    if (
        row.get(
            "feature_version"
        )
        != TEAM_TRAVEL_VERSION
        or int(
            row["season"]
        )
        != int(
            game["season"]
        )
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "Team Travel version/season mismatch"
        )

    if not _positive_integral(
        row.get(
            "anchor_venue_id"
        )
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "invalid anchor venue"
        )

    if (
        not _positive_integral(
            row.get(
                "target_venue_id"
            )
        )
        or int(
            row["target_venue_id"]
        )
        != int(
            game_venue["venue_id"]
        )
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "Team Travel target venue mismatch"
        )

    distance = row.get(
        "distance_from_home_anchor_km"
    )

    if (
        not _finite_real(
            distance
        )
        or float(
            distance
        )
        < 0.0
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "invalid travel distance"
        )

    timezone_shift = row.get(
        "timezone_shift_from_home_anchor_hours"
    )

    absolute_timezone_shift = row.get(
        "absolute_timezone_shift_from_home_anchor_hours"
    )

    if not _finite_real(
        timezone_shift
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "invalid timezone shift"
        )

    if (
        not _finite_real(
            absolute_timezone_shift
        )
        or float(
            absolute_timezone_shift
        )
        < 0.0
        or not isclose(
            float(
                absolute_timezone_shift
            ),
            abs(
                float(
                    timezone_shift
                )
            ),
            rel_tol=0.0,
            abs_tol=1e-12,
        )
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "absolute timezone shift mismatch"
        )

    if (
        row.get(
            "game_venue_source_fingerprint"
        )
        != game_venue.get(
            "source_fingerprint"
        )
    ):
        raise ValueError(
            f"Game {game_id}/{side}: "
            "Game Venue lineage fingerprint mismatch"
        )

    for field in (
        "anchor_source_fingerprint",
        "source_fingerprint",
    ):
        if not _nonempty(
            row.get(
                field
            )
        ):
            raise ValueError(
                f"Game {game_id}/{side}: "
                f"missing Team Travel {field}"
            )


def _array_value(
    column: str,
    value: Any,
) -> float:
    if value is None:
        raise ValueError(
            "Venue & Travel treatment field "
            f"cannot be NULL: {column}"
        )

    if isinstance(
        value,
        (bool, np.bool_),
    ):
        return float(
            value
        )

    if not isinstance(
        value,
        Real,
    ):
        raise ValueError(
            "Venue & Travel treatment field "
            f"is not numeric: {column}"
        )

    try:
        result = float(
            value
        )
    except (
        OverflowError,
        ValueError,
    ) as exc:
        raise ValueError(
            "Invalid Venue & Travel treatment "
            f"field: {column}"
        ) from exc

    if not np.isfinite(
        result
    ):
        raise ValueError(
            "Non-finite Venue & Travel treatment "
            f"field: {column}"
        )

    return result


def paired_arrays(
    rows: Sequence[Mapping[str, Any]],
) -> tuple[
    np.ndarray,
    np.ndarray,
]:
    """Return identical control rows plus ordered Venue & Travel columns."""

    validate_feature_contract()

    control = feature_array(
        rows
    )

    extra = np.empty(
        (
            len(
                rows
            ),
            len(
                VENUE_TRAVEL_COLUMNS
            ),
        ),
        dtype=np.float64,
    )

    for row_index, row in enumerate(
        rows
    ):
        for (
            column_index,
            column,
        ) in enumerate(
            VENUE_TRAVEL_COLUMNS
        ):
            if column not in row:
                raise ValueError(
                    "Missing Venue & Travel "
                    f"treatment field: {column}"
                )

            extra[
                row_index,
                column_index,
            ] = _array_value(
                column,
                row[
                    column
                ],
            )

    treatment = np.column_stack(
        (
            control,
            extra,
        )
    )

    return (
        control,
        treatment,
    )


def prepare_cohort(
    matrix_rows: Sequence[Mapping[str, Any]],
    game_venue_rows: Sequence[Mapping[str, Any]],
    team_travel_rows: Sequence[Mapping[str, Any]],
    cohort: Any,
) -> tuple[
    list[dict[str, Any]],
    dict[str, Any],
]:
    """Join exact Venue & Travel rows to every frozen matrix game."""

    validate_feature_contract()

    matrix = prepare_training_rows(
        matrix_rows,
        cohort.seasons,
    )

    game_ids = {
        int(
            row["game_id"]
        )
        for row in matrix
    }

    venues_by_game: dict[
        int,
        list[Mapping[str, Any]],
    ] = defaultdict(
        list
    )

    for row in game_venue_rows:
        game_id = int(
            row["game_id"]
        )

        if game_id in game_ids:
            venues_by_game[
                game_id
            ].append(
                row
            )

    travel_by_game: dict[
        int,
        list[Mapping[str, Any]],
    ] = defaultdict(
        list
    )

    for row in team_travel_rows:
        game_id = int(
            row["game_id"]
        )

        if game_id in game_ids:
            travel_by_game[
                game_id
            ].append(
                row
            )

    joined_rows: list[
        dict[str, Any]
    ] = []

    for game in matrix:
        game_id = int(
            game["game_id"]
        )

        game_venues = venues_by_game[
            game_id
        ]

        if len(
            game_venues
        ) != 1:
            raise ValueError(
                f"Game {game_id}: expected exactly "
                "one Game Venue Context row"
            )

        game_venue = game_venues[
            0
        ]

        _validate_game_venue_semantics(
            game,
            game_venue,
        )

        travel_rows = travel_by_game[
            game_id
        ]

        if (
            len(
                travel_rows
            )
            != 2
            or len(
                {
                    row["team_id"]
                    for row in travel_rows
                }
            )
            != 2
        ):
            raise ValueError(
                f"Game {game_id}: expected exactly "
                "two Team Travel Context rows"
            )

        home_team_id = int(
            game["home_team_id"]
        )
        away_team_id = int(
            game["away_team_id"]
        )

        expected_teams = {
            home_team_id,
            away_team_id,
        }

        actual_teams = {
            int(
                row["team_id"]
            )
            for row in travel_rows
        }

        if (
            home_team_id
            == away_team_id
            or actual_teams
            != expected_teams
        ):
            raise ValueError(
                f"Game {game_id}: "
                "wrong Team Travel Context teams"
            )

        if not _nonempty(
            game.get(
                "source_fingerprint"
            )
        ):
            raise ValueError(
                f"Game {game_id}: "
                "missing matrix source fingerprint"
            )

        joined = dict(
            game
        )

        for field in GAME_VENUE_PREDICTORS:
            joined[
                field
            ] = game_venue[
                field
            ]

        joined[
            "game_venue_context_source_fingerprint"
        ] = game_venue[
            "source_fingerprint"
        ]

        for (
            side,
            opposite,
        ) in (
            (
                "home",
                "away",
            ),
            (
                "away",
                "home",
            ),
        ):
            team_id = int(
                game[
                    f"{side}_team_id"
                ]
            )

            row = next(
                candidate
                for candidate in travel_rows
                if int(
                    candidate[
                        "team_id"
                    ]
                )
                == team_id
            )

            is_home = row.get(
                "is_home"
            )

            if (
                row.get(
                    "opponent_team_id"
                )
                != game[
                    f"{opposite}_team_id"
                ]
                or not _boolean(
                    is_home
                )
                or bool(
                    is_home
                )
                != (
                    side
                    == "home"
                )
            ):
                raise ValueError(
                    f"Game {game_id}/{side}: "
                    "Team Travel join integrity"
                )

            _validate_team_travel_semantics(
                game,
                game_venue,
                row,
                side=side,
            )

            for field in TEAM_TRAVEL_PREDICTORS:
                joined[
                    f"{side}_{field}"
                ] = row[
                    field
                ]

            joined[
                f"{side}_travel_source_fingerprint"
            ] = row[
                "source_fingerprint"
            ]

        joined_rows.append(
            joined
        )

    paired_arrays(
        joined_rows
    )

    summary = {
        "matrix_games_by_season": {
            str(
                season
            ): sum(
                row["season"]
                == season
                for row in matrix
            )
            for season in cohort.seasons
        },
        "joined_games_by_season": {
            str(
                season
            ): sum(
                row["season"]
                == season
                for row in joined_rows
            )
            for season in cohort.seasons
        },
        "matrix_games": len(
            matrix
        ),
        "joined_games": len(
            joined_rows
        ),
        "game_venue_rows": len(
            joined_rows
        ),
        "team_travel_rows": (
            len(
                joined_rows
            )
            * 2
        ),
        "international_games": sum(
            bool(
                row[
                    "international_venue_flag"
                ]
            )
            for row in joined_rows
        ),
        "nonzero_home_travel_rows": sum(
            float(
                row[
                    "home_distance_from_home_anchor_km"
                ]
            )
            > 0.0
            for row in joined_rows
        ),
    }

    return (
        joined_rows,
        summary,
    )


def experiment_fingerprint(
    rows: Sequence[Mapping[str, Any]],
) -> str:
    """Hash the exact paired experiment population and semantic inputs."""

    ordered = sorted(
        rows,
        key=lambda row: (
            row[
                "kickoff_at"
            ],
            row[
                "game_id"
            ],
        ),
    )

    return build_source_record_hash(
        {
            "experiment_version": (
                EXPERIMENT_VERSION
            ),
            "game_venue_version": (
                GAME_VENUE_VERSION
            ),
            "team_travel_version": (
                TEAM_TRAVEL_VERSION
            ),
            "eligible_games": [
                [
                    row[
                        "game_id"
                    ],
                    row[
                        "source_fingerprint"
                    ],
                    row[
                        "game_venue_context_source_fingerprint"
                    ],
                    row[
                        "home_travel_source_fingerprint"
                    ],
                    row[
                        "away_travel_source_fingerprint"
                    ],
                    [
                        row[
                            column
                        ]
                        for column in VENUE_TRAVEL_COLUMNS
                    ],
                    float(
                        row[
                            "target_home_margin"
                        ]
                    ),
                ]
                for row in ordered
            ],
        }
    )