import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import nfl_quant.models.spread_home_margin_venue_travel_ablation.runner as runner_module
from nfl_quant.models.spread_home_margin_venue_travel_ablation.definitions import (
    EXPERIMENT_VERSION,
    PRIMARY_COHORT,
)
from nfl_quant.models.spread_home_margin_venue_travel_ablation.runner import (
    build_manifest,
    promotion_gate,
    run_ablation,
    write_outputs,
)


def metrics_fixture(
    *,
    mae_improvement: float = 0.1,
    rmse_improvement: float = 0.1,
    mae_ci_low: float = 0.01,
    mse_ci_low: float = 0.01,
) -> dict:
    return {
        "aggregate_oof": {
            "mae_improvement": mae_improvement,
            "rmse_improvement": rmse_improvement,
        },
        "bootstrap": {
            "mae": {
                "ci_95": [
                    mae_ci_low,
                    0.2,
                ]
            },
            "mean_squared_error": {
                "ci_95": [
                    mse_ci_low,
                    1.0,
                ]
            },
        },
    }


def prediction_row() -> dict:
    return {
        "game_id": 1,
        "season": 2019,
        "kickoff_at": datetime(
            2019,
            9,
            8,
            17,
            0,
            tzinfo=UTC,
        ),
        "home_team_id": 10,
        "away_team_id": 20,
        "actual_home_margin": 3.0,
        "control_predicted_home_margin": 2.0,
        "control_error": -1.0,
        "control_absolute_error": 1.0,
        "control_squared_error": 1.0,
        "venue_travel_predicted_home_margin": 2.5,
        "venue_travel_error": -0.5,
        "venue_travel_absolute_error": 0.5,
        "venue_travel_squared_error": 0.25,
        "absolute_error_improvement": 0.5,
        "squared_error_improvement": 0.75,
    }


def test_promotion_gate_requires_all_four_conditions() -> None:
    result = promotion_gate(
        metrics_fixture()
    )

    assert (
        result["automatic_promotion"]
        is False
    )

    assert (
        result["promotion_eligible"]
        is True
    )

    assert all(
        result[
            "required_conditions"
        ].values()
    )


@pytest.mark.parametrize(
    (
        "kwargs",
        "condition",
    ),
    [
        (
            {
                "mae_improvement": 0.0,
            },
            "aggregate_mae_improvement_positive",
        ),
        (
            {
                "rmse_improvement": 0.0,
            },
            "aggregate_rmse_improvement_positive",
        ),
        (
            {
                "mae_ci_low": 0.0,
            },
            "mae_ci_lower_bound_positive",
        ),
        (
            {
                "mse_ci_low": 0.0,
            },
            "mse_ci_lower_bound_positive",
        ),
    ],
)
def test_promotion_gate_fails_when_any_condition_is_not_positive(
    kwargs: dict[str, float],
    condition: str,
) -> None:
    result = promotion_gate(
        metrics_fixture(
            **kwargs
        )
    )

    assert (
        result["promotion_eligible"]
        is False
    )

    assert (
        result[
            "required_conditions"
        ][
            condition
        ]
        is False
    )


def test_write_outputs_creates_expected_artifacts(
    tmp_path: Path,
) -> None:
    metrics = {
        "aggregate_oof": {
            "games": 1,
        }
    }

    manifest = {
        "experiment_version": (
            EXPERIMENT_VERSION
        )
    }

    write_outputs(
        tmp_path,
        metrics,
        manifest,
        [
            prediction_row()
        ],
    )

    metrics_path = (
        tmp_path
        / "metrics.json"
    )

    manifest_path = (
        tmp_path
        / "manifest.json"
    )

    predictions_path = (
        tmp_path
        / "walk_forward_predictions.csv"
    )

    assert metrics_path.exists()
    assert manifest_path.exists()
    assert predictions_path.exists()

    loaded_metrics = json.loads(
        metrics_path.read_text(
            encoding="utf-8"
        )
    )

    loaded_manifest = json.loads(
        manifest_path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        loaded_metrics
        == metrics
    )

    assert (
        loaded_manifest
        == manifest
    )

    with predictions_path.open(
        newline="",
        encoding="utf-8",
    ) as handle:
        rows = list(
            csv.DictReader(
                handle
            )
        )

    assert (
        len(
            rows
        )
        == 1
    )

    assert (
        rows[
            0
        ][
            "kickoff_at"
        ]
        == "2019-09-08T17:00:00+00:00"
    )

    assert (
        rows[
            0
        ][
            "venue_travel_predicted_home_margin"
        ]
        == "2.5"
    )


def test_written_json_disallows_nan(
    tmp_path: Path,
) -> None:
    metrics = {
        "bad": float(
            "nan"
        )
    }

    with pytest.raises(
        ValueError,
    ):
        write_outputs(
            tmp_path,
            metrics,
            {},
            [],
        )


def test_manifest_freezes_feature_and_evaluation_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner_module,
        "experiment_fingerprint",
        lambda rows: (
            "frozen-experiment-fingerprint"
        ),
    )

    summary = {
        "matrix_games": 2227,
        "joined_games": 2227,
        "game_venue_rows": 2227,
        "team_travel_rows": 4454,
        "international_games": 32,
        "nonzero_home_travel_rows": 45,
    }

    predictions = [
        prediction_row()
    ]

    manifest = build_manifest(
        summary=summary,
        predictions=predictions,
        joined_rows=[
            {
                "game_id": 1,
            }
        ],
    )

    assert (
        manifest[
            "experiment_version"
        ]
        == EXPERIMENT_VERSION
    )

    assert (
        manifest[
            "cohort_name"
        ]
        == PRIMARY_COHORT.name
    )

    assert (
        manifest[
            "control_raw_feature_count"
        ]
        == 120
    )

    assert (
        manifest[
            "game_venue_feature_count"
        ]
        == 2
    )

    assert (
        manifest[
            "team_travel_feature_count"
        ]
        == 6
    )

    assert (
        manifest[
            "venue_travel_feature_count"
        ]
        == 8
    )

    assert (
        manifest[
            "treatment_raw_feature_count"
        ]
        == 128
    )

    assert (
        manifest[
            "requested_seasons"
        ]
        == list(
            range(
                2018,
                2026,
            )
        )
    )

    assert (
        manifest[
            "oof_test_seasons"
        ]
        == list(
            range(
                2019,
                2026,
            )
        )
    )

    assert (
        manifest[
            "bootstrap_resamples"
        ]
        == 20_000
    )

    assert (
        manifest[
            "bootstrap_seed"
        ]
        == 42
    )

    assert (
        manifest[
            "ridge_alpha"
        ]
        == 10.0
    )

    assert (
        manifest[
            "solver"
        ]
        == "svd"
    )

    assert (
        manifest[
            "experiment_data_fingerprint"
        ]
        == "frozen-experiment-fingerprint"
    )


def test_manifest_requires_complete_venue_travel_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner_module,
        "experiment_fingerprint",
        lambda rows: "fingerprint",
    )

    manifest = build_manifest(
        summary={},
        predictions=[],
        joined_rows=[],
    )

    policy = manifest[
        "venue_travel_missingness_policy"
    ]

    assert (
        policy[
            "exclude_missing_context"
        ]
        is False
    )

    assert (
        policy[
            "impute_context"
        ]
        is False
    )

    assert (
        policy[
            "require_complete_context"
        ]
        is True
    )

    assert (
        policy[
            "require_finite_treatment_values"
        ]
        is True
    )


def test_manifest_documents_canonical_venue_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner_module,
        "experiment_fingerprint",
        lambda rows: "fingerprint",
    )

    manifest = build_manifest(
        summary={},
        predictions=[],
        joined_rows=[],
    )

    policy = manifest[
        "venue_resolution_policy"
    ]

    assert (
        policy[
            "game_venue_corrections"
        ]
        == "included"
    )

    assert (
        policy[
            "historical_source_revision_reconstruction"
        ]
        is False
    )


class FakeTransaction:
    def __enter__(
        self,
    ) -> FakeTransaction:
        return self

    def __exit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        return None


class FakeConnection:
    def __init__(
        self,
    ) -> None:
        self.execution_options_calls: list[
            dict[str, Any]
        ] = []

        self.executed_sql: list[
            str
        ] = []

        self.begin_calls = 0

    def __enter__(
        self,
    ) -> FakeConnection:
        return self

    def __exit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        return None

    def execution_options(
        self,
        **kwargs: Any,
    ) -> FakeConnection:
        self.execution_options_calls.append(
            kwargs
        )

        return self

    def begin(
        self,
    ) -> FakeTransaction:
        self.begin_calls += 1

        return FakeTransaction()

    def execute(
        self,
        statement: Any,
        parameters: Any = None,
    ) -> None:
        del parameters

        self.executed_sql.append(
            str(
                statement
            )
        )


class FakeEngine:
    def __init__(
        self,
        connection: FakeConnection,
    ) -> None:
        self.connection = connection
        self.connect_calls = 0

    def connect(
        self,
    ) -> FakeConnection:
        self.connect_calls += 1

        return self.connection


def test_run_ablation_uses_one_repeatable_read_read_only_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    connection = FakeConnection()
    engine = FakeEngine(
        connection
    )

    matrix_rows = [
        {
            "kind": "matrix",
        }
    ]

    game_venue_rows = [
        {
            "kind": "game_venue",
        }
    ]

    team_travel_rows = [
        {
            "kind": "team_travel",
        }
    ]

    loader_connections: list[
        FakeConnection
    ] = []

    loader_seasons: list[
        tuple[int, ...]
    ] = []

    def fake_matrix_loader(
        supplied_connection: FakeConnection,
        seasons: tuple[int, ...],
    ) -> list[dict]:
        loader_connections.append(
            supplied_connection
        )

        loader_seasons.append(
            tuple(
                seasons
            )
        )

        return matrix_rows

    def fake_game_venue_loader(
        supplied_connection: FakeConnection,
        seasons: tuple[int, ...],
    ) -> list[dict]:
        loader_connections.append(
            supplied_connection
        )

        loader_seasons.append(
            tuple(
                seasons
            )
        )

        return game_venue_rows

    def fake_team_travel_loader(
        supplied_connection: FakeConnection,
        seasons: tuple[int, ...],
    ) -> list[dict]:
        loader_connections.append(
            supplied_connection
        )

        loader_seasons.append(
            tuple(
                seasons
            )
        )

        return team_travel_rows

    received: dict[
        str,
        Any,
    ] = {}

    def fake_run_from_rows(
        supplied_matrix_rows: list[dict],
        supplied_game_venue_rows: list[dict],
        supplied_team_travel_rows: list[dict],
        *,
        output_dir: Path,
    ) -> dict[str, Any]:
        received[
            "matrix"
        ] = supplied_matrix_rows

        received[
            "game_venue"
        ] = supplied_game_venue_rows

        received[
            "team_travel"
        ] = supplied_team_travel_rows

        received[
            "output_dir"
        ] = output_dir

        return {
            "metrics": {
                "ok": True,
            },
            "manifest": {},
        }

    monkeypatch.setattr(
        runner_module,
        "load_training_rows",
        fake_matrix_loader,
    )

    monkeypatch.setattr(
        runner_module,
        "load_game_venue_rows",
        fake_game_venue_loader,
    )

    monkeypatch.setattr(
        runner_module,
        "load_team_travel_rows",
        fake_team_travel_loader,
    )

    monkeypatch.setattr(
        runner_module,
        "run_from_rows",
        fake_run_from_rows,
    )

    result = run_ablation(
        engine,
        output_dir=tmp_path,
    )

    assert (
        result[
            "metrics"
        ][
            "ok"
        ]
        is True
    )

    assert (
        engine.connect_calls
        == 1
    )

    assert (
        connection.begin_calls
        == 1
    )

    assert (
        connection.execution_options_calls
        == [
            {
                "isolation_level": (
                    "REPEATABLE READ"
                )
            }
        ]
    )

    assert (
        len(
            connection.executed_sql
        )
        == 1
    )

    assert (
        "SET TRANSACTION READ ONLY"
        in connection.executed_sql[
            0
        ]
    )

    assert (
        loader_connections
        == [
            connection,
            connection,
            connection,
        ]
    )

    assert (
        loader_seasons
        == [
            PRIMARY_COHORT.seasons,
            PRIMARY_COHORT.seasons,
            PRIMARY_COHORT.seasons,
        ]
    )

    assert (
        received[
            "matrix"
        ]
        is matrix_rows
    )

    assert (
        received[
            "game_venue"
        ]
        is game_venue_rows
    )

    assert (
        received[
            "team_travel"
        ]
        is team_travel_rows
    )

    assert (
        received[
            "output_dir"
        ]
        == tmp_path
    )