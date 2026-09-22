"""Read-only Rest Context join for the frozen spread ablation."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from math import isclose
from numbers import Integral, Real
from typing import Any

import numpy as np
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from nfl_quant.features.team_game_rest_context.definitions import PREDICTORS
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
)
from nfl_quant.models.spread_home_margin.dataset import (
    feature_array,
    prepare_training_rows,
)
from nfl_quant.models.spread_home_margin_rest_ablation.definitions import (
    EXPERIMENT_VERSION,
    REST_CONTEXT_COLUMNS,
    REST_CONTEXT_VERSION,
    validate_feature_contract,
)

LOAD_REST_CONTEXT_SQL = text(
    """
    SELECT r.*
    FROM features.team_game_rest_context AS r
    JOIN models.game_feature_matrix AS m
      ON m.game_id = r.game_id
    WHERE m.matrix_version = :matrix_version
      AND m.season IN :seasons
      AND m.game_status = 'final'
      AND m.target_home_margin IS NOT NULL
      AND r.feature_version = :rest_context_version
    ORDER BY r.game_id, r.team_id
    """
).bindparams(
    bindparam(
        "seasons",
        expanding=True,
    )
)

_NULLABLE_REST_FIELDS = {
    "rest_hours_since_previous_kickoff",
    "short_rest_flag",
    "extended_rest_flag",
}

_COUNT_FIELDS = {
    "games_in_prior_14_days",
    "games_in_prior_21_days",
}


def load_rest_context_rows(
    connection: Connection,
    seasons: Sequence[int],
) -> list[dict[str, Any]]:
    """Load Rest Context V1 rows paired to the frozen labeled matrix."""

    rows = (
        connection.execute(
            LOAD_REST_CONTEXT_SQL,
            {
                "matrix_version": GAME_MODEL_MATRIX_VERSION,
                "seasons": list(seasons),
                "rest_context_version": REST_CONTEXT_VERSION,
            },
        )
        .mappings()
        .all()
    )

    return [dict(row) for row in rows]


def _finite_real(value: Any) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return False

    if not isinstance(value, Real):
        return False

    try:
        return bool(np.isfinite(float(value)))
    except (OverflowError, ValueError):
        return False


def _boolean(value: Any) -> bool:
    return isinstance(value, (bool, np.bool_))


def _validate_counts(
    row: Mapping[str, Any],
    *,
    game_id: int,
    side: str,
) -> None:
    values: dict[str, int] = {}

    for field in _COUNT_FIELDS:
        value = row.get(field)

        if (
            isinstance(value, (bool, np.bool_))
            or not isinstance(value, Integral)
            or int(value) < 0
        ):
            raise ValueError(
                f"Game {game_id}/{side}: invalid Rest count {field}"
            )

        values[field] = int(value)

    if (
        values["games_in_prior_21_days"]
        < values["games_in_prior_14_days"]
    ):
        raise ValueError(
            f"Game {game_id}/{side}: Rest 21-day count "
            "is below 14-day count"
        )


def _validate_rest_semantics(
    game: Mapping[str, Any],
    row: Mapping[str, Any],
    *,
    side: str,
) -> None:
    game_id = int(game["game_id"])
    target_kickoff = row.get("target_kickoff_at")

    if (
        not isinstance(target_kickoff, datetime)
        or target_kickoff.utcoffset() is None
        or target_kickoff != game["kickoff_at"]
    ):
        raise ValueError(
            f"Game {game_id}/{side}: Rest target kickoff mismatch"
        )

    _validate_counts(
        row,
        game_id=game_id,
        side=side,
    )

    previous_game_id = row.get("previous_game_id")
    previous_kickoff = row.get("previous_kickoff_at")
    rest_hours = row.get("rest_hours_since_previous_kickoff")
    short_flag = row.get("short_rest_flag")
    extended_flag = row.get("extended_rest_flag")

    if previous_game_id is None:
        if (
            previous_kickoff is not None
            or rest_hours is not None
            or short_flag is not None
            or extended_flag is not None
        ):
            raise ValueError(
                f"Game {game_id}/{side}: invalid Rest cold-start nullability"
            )

        if (
            row["games_in_prior_14_days"] != 0
            or row["games_in_prior_21_days"] != 0
        ):
            raise ValueError(
                f"Game {game_id}/{side}: Rest cold start must have zero counts"
            )

        return

    if not isinstance(previous_kickoff, datetime) or previous_kickoff.utcoffset() is None:
        raise ValueError(f"Game {game_id}/{side}: invalid previous kickoff")

    target_kickoff_utc = target_kickoff.astimezone(UTC)
    previous_kickoff_utc = previous_kickoff.astimezone(UTC)

    if previous_kickoff_utc >= target_kickoff_utc:
        raise ValueError(f"Game {game_id}/{side}: invalid previous kickoff")

    if not _finite_real(rest_hours) or float(rest_hours) <= 0:
        raise ValueError(f"Game {game_id}/{side}: invalid Rest hours")

    expected_hours = (target_kickoff_utc - previous_kickoff_utc).total_seconds() / 3600.0

    if not isclose(
        float(rest_hours),
        expected_hours,
        rel_tol=0.0,
        abs_tol=1e-9,
    ):
        raise ValueError(
            f"Game {game_id}/{side}: Rest hours do not match kickoffs"
        )

    if not _boolean(short_flag) or not _boolean(extended_flag):
        raise ValueError(
            f"Game {game_id}/{side}: Rest flags must be boolean"
        )

    if bool(short_flag) != (float(rest_hours) < 156.0):
        raise ValueError(
            f"Game {game_id}/{side}: short-rest flag mismatch"
        )

    if bool(extended_flag) != (float(rest_hours) > 180.0):
        raise ValueError(
            f"Game {game_id}/{side}: extended-rest flag mismatch"
        )


def _array_value(
    column: str,
    value: Any,
) -> float:
    base_field = column.removeprefix(
        "home_"
    ).removeprefix(
        "away_"
    )

    if value is None:
        if base_field not in _NULLABLE_REST_FIELDS:
            raise ValueError(
                f"Rest treatment field cannot be NULL: {column}"
            )

        return np.nan

    if isinstance(value, (bool, np.bool_)):
        return float(value)

    if not isinstance(value, Real):
        raise ValueError(
            f"Rest treatment field is not numeric: {column}"
        )

    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(
            f"Invalid Rest treatment field: {column}"
        ) from exc

    if not np.isfinite(result):
        raise ValueError(
            f"Non-finite Rest treatment field: {column}"
        )

    return result


def paired_arrays(
    rows: Sequence[Mapping[str, Any]],
) -> tuple[np.ndarray, np.ndarray]:
    """Return identical control rows plus ordered Rest treatment columns."""

    validate_feature_contract()

    control = feature_array(rows)

    extra = np.empty(
        (len(rows), len(REST_CONTEXT_COLUMNS)),
        dtype=np.float64,
    )

    for row_index, row in enumerate(rows):
        for column_index, column in enumerate(
            REST_CONTEXT_COLUMNS
        ):
            if column not in row:
                raise ValueError(
                    f"Missing Rest treatment field: {column}"
                )

            extra[row_index, column_index] = _array_value(
                column,
                row[column],
            )

    treatment = np.column_stack(
        (
            control,
            extra,
        )
    )

    return control, treatment


def prepare_cohort(
    matrix_rows: Sequence[Mapping[str, Any]],
    rest_rows: Sequence[Mapping[str, Any]],
    cohort: Any,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Join exact paired Rest rows to every frozen matrix game."""

    validate_feature_contract()

    matrix = prepare_training_rows(
        matrix_rows,
        cohort.seasons,
    )

    game_ids = {
        row["game_id"]
        for row in matrix
    }

    by_game: dict[int, list[Mapping[str, Any]]] = defaultdict(list)

    for row in rest_rows:
        if row["game_id"] in game_ids:
            by_game[int(row["game_id"])].append(row)

    joined_rows: list[dict[str, Any]] = []
    cold_start_team_rows = 0

    for game in matrix:
        game_id = int(game["game_id"])
        game_rest_rows = by_game[game_id]

        if (
            len(game_rest_rows) != 2
            or len(
                {
                    row["team_id"]
                    for row in game_rest_rows
                }
            )
            != 2
        ):
            raise ValueError(
                f"Game {game_id}: expected exactly two Rest Context rows"
            )

        expected_teams = {
            game["home_team_id"],
            game["away_team_id"],
        }

        actual_teams = {
            row["team_id"]
            for row in game_rest_rows
        }

        if (
            game["home_team_id"] == game["away_team_id"]
            or actual_teams != expected_teams
        ):
            raise ValueError(
                f"Game {game_id}: wrong Rest Context teams"
            )

        if not game.get("source_fingerprint"):
            raise ValueError(
                f"Game {game_id}: missing matrix source fingerprint"
            )

        joined = dict(game)

        for side, opposite in (
            ("home", "away"),
            ("away", "home"),
        ):
            team_id = game[f"{side}_team_id"]

            row = next(
                candidate
                for candidate in game_rest_rows
                if candidate["team_id"] == team_id
            )

            is_home = row.get("is_home")

            if (
                row.get("feature_version") != REST_CONTEXT_VERSION
                or row.get("season") != game["season"]
                or row.get("opponent_team_id")
                != game[f"{opposite}_team_id"]
                or not _boolean(is_home)
                or bool(is_home) != (side == "home")
            ):
                raise ValueError(
                    f"Game {game_id}/{side}: Rest Context join integrity"
                )

            if not row.get("source_fingerprint"):
                raise ValueError(
                    f"Game {game_id}/{side}: missing Rest source fingerprint"
                )

            _validate_rest_semantics(
                game,
                row,
                side=side,
            )

            if row.get("previous_game_id") is None:
                cold_start_team_rows += 1

            for field in PREDICTORS:
                joined[f"{side}_{field}"] = row[field]

            joined[
                f"{side}_rest_source_fingerprint"
            ] = row["source_fingerprint"]

        joined_rows.append(joined)

    paired_arrays(joined_rows)

    summary = {
        "matrix_games_by_season": {
            str(season): sum(
                row["season"] == season
                for row in matrix
            )
            for season in cohort.seasons
        },
        "joined_games_by_season": {
            str(season): sum(
                row["season"] == season
                for row in joined_rows
            )
            for season in cohort.seasons
        },
        "matrix_games": len(matrix),
        "joined_games": len(joined_rows),
        "rest_team_rows": len(joined_rows) * 2,
        "cold_start_team_rows": cold_start_team_rows,
    }

    return joined_rows, summary


def experiment_fingerprint(
    rows: Sequence[Mapping[str, Any]],
) -> str:
    """Hash the exact paired experiment population and semantic inputs."""

    ordered = sorted(
        rows,
        key=lambda row: (
            row["kickoff_at"],
            row["game_id"],
        ),
    )

    return build_source_record_hash(
        {
            "experiment_version": EXPERIMENT_VERSION,
            "rest_context_version": REST_CONTEXT_VERSION,
            "eligible_games": [
                [
                    row["game_id"],
                    row["source_fingerprint"],
                    row["home_rest_source_fingerprint"],
                    row["away_rest_source_fingerprint"],
                    [
                        row[column]
                        for column in REST_CONTEXT_COLUMNS
                    ],
                    float(row["target_home_margin"]),
                ]
                for row in ordered
            ],
        }
    )