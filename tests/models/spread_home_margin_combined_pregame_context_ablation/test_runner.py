"""Offline orchestration, artifact, snapshot, and CLI contracts."""

import csv
import importlib.util
import json
import sys
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation import evaluation as e
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation import runner as r
from nfl_quant.models.spread_home_margin_combined_pregame_context_ablation.definitions import (
    ADDED_COLUMNS,
    COHORTS,
    CONTROL_COLUMNS,
    DEFAULT_OUTPUT_DIR,
    EXCLUSION_COLUMNS,
    EXPERIMENT_VERSION,
    PREDICTION_COLUMNS,
    TREATMENT_COLUMNS,
)


@pytest.fixture
def sources(inputs):
    result = [[], [], []]
    for year in range(2018, 2026):
        data = deepcopy(inputs)
        for group in data:
            for row in group:
                row.update(game_id=year, season=year)
                field = "kickoff_at" if "kickoff_at" in row else "target_kickoff_at"
                row[field] = row[field].replace(year=year)
        for row in data[1]:
            row["availability_source_time_basis"] = (
                "week_aligned_backfill" if year == 2025 else "source_modified"
            )
        for dest, group in zip(result, data, strict=True):
            dest.extend(group)
    return result


@pytest.fixture(autouse=True)
def small_bootstrap(monkeypatch):
    monkeypatch.setattr(e, "BOOTSTRAP_RESAMPLES", 17)


@pytest.mark.parametrize(
    "choice,names",
    [
        ("primary", ["primary_strict"]),
        ("sensitivity", ["sensitivity_2025_backfill"]),
        ("all", ["primary_strict", "sensitivity_2025_backfill"]),
    ],
)
def test_orchestration_and_manifest(sources, tmp_path, monkeypatch, choice, names):
    events, eligible = [], {}
    prepare, evaluate, fingerprint, assess = (
        r.prepare_cohort,
        r.evaluate_walk_forward,
        r.experiment_fingerprint,
        r.promotion_assessment,
    )

    def prepare_spy(matrix, context, venue, spec):
        assert (matrix, context, venue) == tuple(sources)
        events.append(("prepare", spec.name))
        result = prepare(matrix, context, venue, spec)
        eligible[spec.name] = result[0]
        return result

    def evaluate_spy(rows, seasons):
        spec = next(s for s in COHORTS.values() if s.seasons == seasons)
        assert rows is eligible[spec.name]
        events.append(("evaluate", spec.name))
        return evaluate(rows, seasons)

    def fingerprint_spy(rows, spec):
        assert rows is eligible[spec.name]
        return fingerprint(rows, spec)

    def assess_spy(metrics, spec):
        events.append(("assess", spec.name))
        return assess(metrics, spec)

    for name, spy in (
        ("prepare_cohort", prepare_spy),
        ("evaluate_walk_forward", evaluate_spy),
        ("experiment_fingerprint", fingerprint_spy),
        ("promotion_assessment", assess_spy),
    ):
        monkeypatch.setattr(r, name, spy)
    result = r.run_from_rows(*sources, cohort=choice, output_dir=tmp_path)
    assert list(result) == names
    assert events == [
        (stage, name) for stage in ("prepare", "evaluate", "assess") for name in names
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)
    for name, payload in result.items():
        m = payload["manifest"]
        spec = next(s for s in COHORTS.values() if s.name == name)
        assert m["experiment_version"] == EXPERIMENT_VERSION
        assert m["cohort_name"] == name and m["cohort_temporal_standard"] == spec.temporal_standard
        assert m["temporal_limitations"] == spec.temporal_limitations
        assert (m["matrix_version"], m["integrated_context_version"], m["game_venue_version"]) == (
            "game_matrix_v1",
            "team_game_pregame_context_v1",
            "game_venue_context_v1",
        )
        assert (
            m["control_raw_feature_count"],
            m["added_context_feature_count"],
            m["treatment_raw_feature_count"],
        ) == (120, 48, 168)
        assert m["control_feature_columns"] == list(CONTROL_COLUMNS)
        assert m["added_feature_columns"] == list(ADDED_COLUMNS)
        assert m["treatment_feature_columns"] == list(TREATMENT_COLUMNS)
        assert m["ridge_alpha"] == 10 and m["solver"] == "svd"
        assert m["preprocessing"] == dict(
            imputer=dict(strategy="median", add_indicator=True, keep_empty_features=True),
            scaler="StandardScaler",
            fit_scope="training fold only",
        )
        assert m["requested_seasons"] == list(spec.seasons)
        assert m["oof_test_seasons"] == list(spec.seasons[1:])
        assert m["oof_game_count"] == len(spec.seasons) - 1
        assert m["experiment_data_fingerprint"] == fingerprint(eligible[name], spec)
        assert (
            m["bootstrap_resamples"],
            m["bootstrap_seed"],
            m["confidence_level"],
            m["method"],
        ) == (20000, 42, 0.95, "paired game-level percentile")
        assert len(m["fold_shapes"]) == len(spec.seasons) - 1
        assert all(set(fold) == set(r.FOLD_SHAPE_FIELDS) for fold in m["fold_shapes"])
        for key in (
            "matrix_games_by_season",
            "eligible_games_by_season",
            "excluded_games_by_season",
            "excluded_games_by_season_reason",
            "exclusion_side_records",
            "candidate_distributions",
            "context_null_counts",
        ):
            assert key in m
        assert set(m["library_versions"]) == {"numpy", "scikit-learn", "scipy", "joblib"}
        assert m["python_version"]
        assert m["promotion_policy"]["automatic_promotion"] is False
        assert m["promotion_policy"]["eligible_cohort"] == "primary_strict"
        assert len(m["promotion_policy"]["required_conditions"]) == 4
        assert m["promotion_policy"]["sensitivity_can_rescue_primary"] is False
        assert m["promotion_assessment"] == payload["metrics"]["promotion_assessment"]
        if name == "sensitivity_2025_backfill":
            assert m["promotion_assessment"]["eligible"] is False
        directory = tmp_path / name
        assert {p.name for p in directory.iterdir()} == {
            "metrics.json",
            "manifest.json",
            "walk_forward_predictions.csv",
            "exclusions.csv",
        }
        for kind in ("metrics", "manifest"):
            text = (directory / f"{kind}.json").read_text(encoding="utf-8")
            assert (
                text == json.dumps(payload[kind], indent=2, sort_keys=True, allow_nan=False) + "\n"
            )
        with (directory / "walk_forward_predictions.csv").open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == PREDICTION_COLUMNS
            records = list(reader)
        assert [int(row["game_id"]) for row in records] == list(spec.seasons[1:])
        assert all(row["kickoff_at"].endswith("+00:00") for row in records)
        with (directory / "exclusions.csv").open(newline="", encoding="utf-8") as f:
            assert list(csv.reader(f)) == [list(EXCLUSION_COLUMNS)]


@pytest.mark.parametrize("stage", ["prepare", "evaluate", "manifest", "serialize"])
@pytest.mark.parametrize("existing", [False, True])
def test_all_failures_leave_outputs_untouched(sources, tmp_path, monkeypatch, stage, existing):
    root = tmp_path / "output"
    if existing:
        directory = root / "primary_strict"
        directory.mkdir(parents=True)
        for name in (
            "metrics.json",
            "manifest.json",
            "walk_forward_predictions.csv",
            "exclusions.csv",
        ):
            (directory / name).write_text("existing", encoding="utf-8")
    before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    attribute = {
        "prepare": "prepare_cohort",
        "evaluate": "evaluate_walk_forward",
        "manifest": "_manifest",
        "serialize": "_serialize_outputs",
    }[stage]
    original = getattr(r, attribute)
    calls = 0

    def fail_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("synthetic sensitivity failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(r, attribute, fail_second)
    with pytest.raises(ValueError, match="synthetic sensitivity failure"):
        r.run_from_rows(*sources, output_dir=root)
    assert calls == 2
    after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert before == after
    assert root.exists() is existing


def test_writer_utc_exclusions_overwrite_and_nan(tmp_path):
    from datetime import datetime

    record = dict.fromkeys(PREDICTION_COLUMNS, 0)
    record["kickoff_at"] = datetime(2024, 1, 1, 3, tzinfo=timezone(timedelta(hours=3)))
    exclusions = [
        dict(
            zip(
                EXCLUSION_COLUMNS,
                (2024, 1, side, "missing_source", "missing_source", "missing_source"),
                strict=True,
            )
        )
        for side in ("home", "away")
    ]
    r.write_outputs(tmp_path, {"label": "é"}, {}, [record], exclusions)
    with (tmp_path / "walk_forward_predictions.csv").open(newline="", encoding="utf-8") as f:
        assert list(csv.DictReader(f))[0]["kickoff_at"] == "2024-01-01T00:00:00+00:00"
    with (tmp_path / "exclusions.csv").open(newline="", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 2
    r.write_outputs(tmp_path, {"new": True}, {}, [], [])
    assert json.loads((tmp_path / "metrics.json").read_text()) == {"new": True}
    assert len(list(tmp_path.iterdir())) == 4
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError):
        r.write_outputs(tmp_path, {}, {"bad": float("nan")}, [], [])
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError):
        r.write_outputs(tmp_path / "absent", {"bad": float("inf")}, {}, [], [])
    assert not (tmp_path / "absent").exists()


@pytest.mark.parametrize("choice,end", [("primary", 2024), ("sensitivity", 2025), ("all", 2025)])
def test_one_read_only_snapshot_closed_before_processing(monkeypatch, tmp_path, choice, end):
    events = []

    class Connection:
        def execution_options(self, **kwargs):
            assert kwargs == {"isolation_level": "REPEATABLE READ"}
            events.append("isolation")
            return self

        @contextmanager
        def begin(self):
            events.append("begin")
            yield
            events.append("end")

        def execute(self, statement):
            assert str(statement) == "SET TRANSACTION READ ONLY"
            events.append("read_only")

    connection = Connection()

    class Engine:
        @contextmanager
        def connect(self):
            events.append("connect")
            yield connection
            events.append("close")

    returned = []
    for name in ("load_training_rows", "load_pregame_context_rows", "load_game_venue_rows"):

        def loader(conn, seasons, name=name):
            assert conn is connection and seasons == list(range(2018, end + 1))
            assert events[-1] not in ("end", "close")
            events.append(name)
            result = [name]
            returned.append(result)
            return result

        monkeypatch.setattr(r, name, loader)

    def process(*args, **kwargs):
        assert list(args) == returned and events[-2:] == ["end", "close"]
        assert kwargs == dict(cohort=choice, output_dir=tmp_path)
        return {"sentinel": True}

    monkeypatch.setattr(r, "run_from_rows", process)
    assert r.run_ablation(Engine(), cohort=choice, output_dir=tmp_path) == {"sentinel": True}
    assert events == [
        "connect",
        "isolation",
        "begin",
        "read_only",
        "load_training_rows",
        "load_pregame_context_rows",
        "load_game_venue_rows",
        "end",
        "close",
    ]


def load_cli(monkeypatch):
    import nfl_quant.db.engine as engine_module

    forbidden = MagicMock(side_effect=AssertionError("engine built during import"))
    monkeypatch.setattr(engine_module, "build_engine", forbidden)
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/modeling/run_spread_home_margin_combined_pregame_context_ablation.py"
    )
    spec = importlib.util.spec_from_file_location("combined_cli_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    forbidden.assert_not_called()
    return module


@pytest.mark.parametrize("choice", [None, "primary", "sensitivity"])
@pytest.mark.parametrize("fail", [False, True])
def test_cli_mocked_success_failure_disposal(monkeypatch, tmp_path, capsys, choice, fail):
    cli = load_cli(monkeypatch)
    engine = MagicMock()
    build = MagicMock(return_value=engine)
    monkeypatch.setattr(cli, "build_engine", build)
    result = {
        "primary_strict": {
            "metrics": {"aggregate_oof": {"games": 1}, "promotion_assessment": {"eligible": False}},
            "manifest": {"secret": "must not print"},
        }
    }
    run = MagicMock(side_effect=ValueError("synthetic") if fail else None, return_value=result)
    monkeypatch.setattr(cli, "run_ablation", run)
    args = ["cli"] + (["--cohort", choice, "--output-dir", str(tmp_path)] if choice else [])
    monkeypatch.setattr(sys, "argv", args)
    if fail:
        with pytest.raises(ValueError, match="synthetic"):
            cli.main()
    else:
        cli.main()
        stdout = capsys.readouterr().out
        assert json.loads(stdout) == {"primary_strict": result["primary_strict"]["metrics"]}
        assert (
            "secret" not in stdout and "must not print" not in stdout and "postgres" not in stdout
        )
    build.assert_called_once_with()
    engine.dispose.assert_called_once_with()
    run.assert_called_once_with(
        engine, cohort=choice or "all", output_dir=tmp_path if choice else DEFAULT_OUTPUT_DIR
    )


def test_default_output_contract():
    assert DEFAULT_OUTPUT_DIR == Path("outputs/experiments") / EXPERIMENT_VERSION
