from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from nfl_quant.features.venue_travel_context.definitions import (
    GAME_VENUE_VERSION,
    TEAM_TRAVEL_VERSION,
)
from nfl_quant.models.game_feature_matrix.definitions import (
    GAME_MODEL_MATRIX_VERSION,
    MODEL_FEATURE_COLUMNS,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.dataset import (
    LOAD_GAME_VENUE_CONTEXT_SQL,
    LOAD_TEAM_TRAVEL_CONTEXT_SQL,
    experiment_fingerprint,
    paired_arrays,
    prepare_cohort,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    PRIMARY_COHORT,
)


def matrix_row(
    *,
    game_id: int = 1,
    season: int = 2018,
    kickoff: datetime | None = None,
) -> dict:
    kickoff = kickoff or datetime(
        2018,
        9,
        9,
        17,
        0,
        tzinfo=UTC,
    )

    row = {
        column: 0.0
        for column in MODEL_FEATURE_COLUMNS
    }

    row.update(
        {
            "game_id": game_id,
            "season": season,
            "season_phase": "regular",
            "week": 1,
            "kickoff_at": kickoff,
            "home_team_id": 10,
            "away_team_id": 20,
            "source_fingerprint": f"matrix-{game_id}",
            "matrix_version": GAME_MODEL_MATRIX_VERSION,
            "game_status": "final",
            "target_home_margin": 3.0,
        }
    )

    return row


def game_venue_row(
    game: dict,
    *,
    venue_id: int = 30,
    elevation_m: float = 123.5,
    international: bool = True,
) -> dict:
    return {
        "game_id": game["game_id"],
        "season": game["season"],
        "target_kickoff_at": game["kickoff_at"],
        "feature_version": GAME_VENUE_VERSION,
        "venue_id": venue_id,
        "venue_elevation_m": elevation_m,
        "international_venue_flag": international,
        "venue_source_fingerprint": (
            f"canonical-venue-{venue_id}"
        ),
        "source_fingerprint": (
            f"game-venue-{game['game_id']}"
        ),
    }


def travel_row(
    game: dict,
    venue: dict,
    *,
    side: str,
) -> dict:
    is_home = side == "home"

    team_id = (
        game["home_team_id"]
        if is_home
        else game["away_team_id"]
    )

    opponent_team_id = (
        game["away_team_id"]
        if is_home
        else game["home_team_id"]
    )

    if is_home:
        anchor_venue_id = 10
        distance = 100.0
        timezone_shift = -2.0
    else:
        anchor_venue_id = 20
        distance = 200.0
        timezone_shift = 3.0

    return {
        "game_id": game["game_id"],
        "team_id": team_id,
        "opponent_team_id": opponent_team_id,
        "is_home": is_home,
        "season": game["season"],
        "target_kickoff_at": game["kickoff_at"],
        "feature_version": TEAM_TRAVEL_VERSION,
        "anchor_venue_id": anchor_venue_id,
        "target_venue_id": venue["venue_id"],
        "distance_from_home_anchor_km": distance,
        "timezone_shift_from_home_anchor_hours": (
            timezone_shift
        ),
        "absolute_timezone_shift_from_home_anchor_hours": abs(
            timezone_shift
        ),
        "anchor_source_fingerprint": (
            f"anchor-{game['game_id']}-{side}"
        ),
        "game_venue_source_fingerprint": (
            venue["source_fingerprint"]
        ),
        "source_fingerprint": (
            f"travel-{game['game_id']}-{side}"
        ),
    }


def travel_pair(
    game: dict,
    venue: dict,
) -> list[dict]:
    return [
        travel_row(
            game,
            venue,
            side="home",
        ),
        travel_row(
            game,
            venue,
            side="away",
        ),
    ]


def joined_fixture() -> tuple[
    dict,
    list[dict],
    dict,
]:
    game = matrix_row()
    venue = game_venue_row(
        game
    )
    travel = travel_pair(
        game,
        venue,
    )

    rows, summary = prepare_cohort(
        [game],
        [venue],
        travel,
        PRIMARY_COHORT,
    )

    assert len(rows) == 1

    return (
        rows[0],
        travel,
        summary,
    )


def test_prepare_cohort_joins_exact_context_rows() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    rows, summary = prepare_cohort(
        [game],
        [venue],
        travel_pair(
            game,
            venue,
        ),
        PRIMARY_COHORT,
    )

    assert len(rows) == 1

    assert summary["matrix_games"] == 1
    assert summary["joined_games"] == 1
    assert summary["game_venue_rows"] == 1
    assert summary["team_travel_rows"] == 2
    assert summary["international_games"] == 1
    assert (
        summary[
            "nonzero_home_travel_rows"
        ]
        == 1
    )

    row = rows[0]

    assert (
        row["venue_elevation_m"]
        == 123.5
    )
    assert (
        row["international_venue_flag"]
        is True
    )

    assert (
        row[
            "home_distance_from_home_anchor_km"
        ]
        == 100.0
    )
    assert (
        row[
            "away_distance_from_home_anchor_km"
        ]
        == 200.0
    )


def test_paired_arrays_have_frozen_120_to_128_shape() -> None:
    row, _, _ = joined_fixture()

    control, treatment = paired_arrays(
        [row]
    )

    assert control.shape == (
        1,
        120,
    )

    assert treatment.shape == (
        1,
        128,
    )

    np.testing.assert_array_equal(
        treatment[
            :,
            :120,
        ],
        control,
    )


def test_paired_arrays_preserve_exact_treatment_order() -> None:
    row, _, _ = joined_fixture()

    _, treatment = paired_arrays(
        [row]
    )

    expected = np.asarray(
        [
            123.5,
            1.0,
            100.0,
            -2.0,
            2.0,
            200.0,
            3.0,
            3.0,
        ],
        dtype=np.float64,
    )

    np.testing.assert_allclose(
        treatment[
            0,
            120:,
        ],
        expected,
    )


def test_missing_game_venue_row_fails() -> None:
    game = matrix_row()

    with pytest.raises(
        ValueError,
        match=(
            "expected exactly one "
            "Game Venue Context row"
        ),
    ):
        prepare_cohort(
            [game],
            [],
            [],
            PRIMARY_COHORT,
        )


def test_duplicate_game_venue_row_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    with pytest.raises(
        ValueError,
        match=(
            "expected exactly one "
            "Game Venue Context row"
        ),
    ):
        prepare_cohort(
            [game],
            [
                venue,
                dict(
                    venue
                ),
            ],
            travel_pair(
                game,
                venue,
            ),
            PRIMARY_COHORT,
        )


def test_missing_team_travel_row_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    with pytest.raises(
        ValueError,
        match=(
            "expected exactly two "
            "Team Travel Context rows"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel[:1],
            PRIMARY_COHORT,
        )


def test_duplicate_team_travel_identity_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    home = travel_row(
        game,
        venue,
        side="home",
    )

    with pytest.raises(
        ValueError,
        match=(
            "expected exactly two "
            "Team Travel Context rows"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            [
                home,
                dict(
                    home
                ),
            ],
            PRIMARY_COHORT,
        )


def test_wrong_team_population_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[1]["team_id"] = 999

    with pytest.raises(
        ValueError,
        match=(
            "wrong Team Travel "
            "Context teams"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_wrong_home_away_orientation_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0]["is_home"] = False

    with pytest.raises(
        ValueError,
        match="Team Travel join integrity",
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_wrong_opponent_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "opponent_team_id"
    ] = 999

    with pytest.raises(
        ValueError,
        match="Team Travel join integrity",
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_game_venue_kickoff_mismatch_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    venue[
        "target_kickoff_at"
    ] += timedelta(
        minutes=1
    )

    with pytest.raises(
        ValueError,
        match=(
            "Game Venue target "
            "kickoff mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel_pair(
                game,
                venue,
            ),
            PRIMARY_COHORT,
        )


def test_team_travel_kickoff_mismatch_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "target_kickoff_at"
    ] += timedelta(
        minutes=1
    )

    with pytest.raises(
        ValueError,
        match=(
            "Team Travel target "
            "kickoff mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_game_venue_version_mismatch_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    venue["feature_version"] = (
        "wrong_version"
    )

    with pytest.raises(
        ValueError,
        match=(
            "Game Venue "
            "version/season mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel_pair(
                game,
                venue,
            ),
            PRIMARY_COHORT,
        )


def test_team_travel_version_mismatch_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "feature_version"
    ] = "wrong_version"

    with pytest.raises(
        ValueError,
        match=(
            "Team Travel "
            "version/season mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_target_venue_must_match_game_venue() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "target_venue_id"
    ] = 999

    with pytest.raises(
        ValueError,
        match=(
            "Team Travel target "
            "venue mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_game_venue_lineage_must_match() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "game_venue_source_fingerprint"
    ] = "wrong-lineage"

    with pytest.raises(
        ValueError,
        match=(
            "Game Venue lineage "
            "fingerprint mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_negative_distance_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "distance_from_home_anchor_km"
    ] = -1.0

    with pytest.raises(
        ValueError,
        match="invalid travel distance",
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_absolute_timezone_shift_must_match_signed_shift() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "absolute_timezone_shift_from_home_anchor_hours"
    ] = 7.0

    with pytest.raises(
        ValueError,
        match=(
            "absolute timezone "
            "shift mismatch"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_null_treatment_value_fails() -> None:
    row, _, _ = joined_fixture()

    row[
        "home_distance_from_home_anchor_km"
    ] = None

    with pytest.raises(
        ValueError,
        match=(
            "treatment field "
            "cannot be NULL"
        ),
    ):
        paired_arrays(
            [row]
        )


def test_nonfinite_treatment_value_fails() -> None:
    row, _, _ = joined_fixture()

    row[
        "away_timezone_shift_from_home_anchor_hours"
    ] = np.inf

    with pytest.raises(
        ValueError,
        match=(
            "Non-finite Venue & Travel "
            "treatment field"
        ),
    ):
        paired_arrays(
            [row]
        )


def test_missing_treatment_column_fails() -> None:
    row, _, _ = joined_fixture()

    del row[
        "venue_elevation_m"
    ]

    with pytest.raises(
        ValueError,
        match=(
            "Missing Venue & Travel "
            "treatment field"
        ),
    ):
        paired_arrays(
            [row]
        )


def test_missing_matrix_source_fingerprint_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    game[
        "source_fingerprint"
    ] = ""

    with pytest.raises(
        ValueError,
        match=(
            "missing matrix "
            "source fingerprint"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel_pair(
                game,
                venue,
            ),
            PRIMARY_COHORT,
        )


def test_missing_game_venue_source_fingerprint_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    venue[
        "source_fingerprint"
    ] = ""

    with pytest.raises(
        ValueError,
        match=(
            "missing Game Venue "
            "source_fingerprint"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel_pair(
                game,
                venue,
            ),
            PRIMARY_COHORT,
        )


def test_missing_team_travel_source_fingerprint_fails() -> None:
    game = matrix_row()
    venue = game_venue_row(
        game
    )

    travel = travel_pair(
        game,
        venue,
    )

    travel[0][
        "source_fingerprint"
    ] = ""

    with pytest.raises(
        ValueError,
        match=(
            "missing Team Travel "
            "source_fingerprint"
        ),
    ):
        prepare_cohort(
            [game],
            [venue],
            travel,
            PRIMARY_COHORT,
        )


def test_experiment_fingerprint_is_order_stable() -> None:
    first = matrix_row(
        game_id=1,
    )

    second = matrix_row(
        game_id=2,
        kickoff=datetime(
            2018,
            9,
            16,
            17,
            0,
            tzinfo=UTC,
        ),
    )

    first_venue = game_venue_row(
        first
    )
    second_venue = game_venue_row(
        second
    )

    first_rows, _ = prepare_cohort(
        [first],
        [first_venue],
        travel_pair(
            first,
            first_venue,
        ),
        PRIMARY_COHORT,
    )

    second_rows, _ = prepare_cohort(
        [second],
        [second_venue],
        travel_pair(
            second,
            second_venue,
        ),
        PRIMARY_COHORT,
    )

    rows = (
        first_rows
        + second_rows
    )

    assert experiment_fingerprint(
        rows
    ) == experiment_fingerprint(
        list(
            reversed(
                rows
            )
        )
    )


def test_experiment_fingerprint_changes_with_venue_value() -> None:
    row, _, _ = joined_fixture()

    before = experiment_fingerprint(
        [row]
    )

    changed = dict(
        row
    )

    changed[
        "venue_elevation_m"
    ] = 124.5

    assert experiment_fingerprint(
        [changed]
    ) != before


def test_experiment_fingerprint_changes_with_travel_value() -> None:
    row, _, _ = joined_fixture()

    before = experiment_fingerprint(
        [row]
    )

    changed = dict(
        row
    )

    changed[
        "home_distance_from_home_anchor_km"
    ] = 101.0

    assert experiment_fingerprint(
        [changed]
    ) != before


def test_experiment_fingerprint_changes_with_lineage() -> None:
    row, _, _ = joined_fixture()

    before = experiment_fingerprint(
        [row]
    )

    changed = dict(
        row
    )

    changed[
        "game_venue_context_source_fingerprint"
    ] = "different-game-venue-lineage"

    assert experiment_fingerprint(
        [changed]
    ) != before


def test_dataset_queries_use_frozen_labeled_matrix_population() -> None:
    game_venue_sql = str(
        LOAD_GAME_VENUE_CONTEXT_SQL
    )

    travel_sql = str(
        LOAD_TEAM_TRAVEL_CONTEXT_SQL
    )

    for sql in (
        game_venue_sql,
        travel_sql,
    ):
        assert (
            "models.game_feature_matrix"
            in sql
        )

        assert (
            "m.matrix_version = :matrix_version"
            in sql
        )

        assert (
            "m.game_status = 'final'"
            in sql
        )

        assert (
            "m.target_home_margin IS NOT NULL"
            in sql
        )

    assert (
        "v.feature_version = :game_venue_version"
        in game_venue_sql
    )

    assert (
        "t.feature_version = :team_travel_version"
        in travel_sql
    )