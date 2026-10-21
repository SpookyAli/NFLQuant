"""Synthetic production candidate contracts; no live database or evaluation runs."""

import csv
import hashlib
import importlib.util
import json
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from nfl_quant.models.spread_home_margin.dataset import DATA_FIELDS
from nfl_quant.models.spread_home_margin.dataset import feature_array as matrix_array
from nfl_quant.models.spread_home_margin.model import build_pipeline
from nfl_quant.models.spread_home_margin_elo_v1 import artifact as a
from nfl_quant.models.spread_home_margin_elo_v1 import dataset as d
from nfl_quant.models.spread_home_margin_elo_v1 import definitions as c
from nfl_quant.models.spread_home_margin_elo_v1 import prospective as p

T = datetime(2026, 10, 2, 0, 15, tzinfo=UTC)


@pytest.fixture(autouse=True)
def publication_clock(monkeypatch):
    monkeypatch.setattr(p, "utc_now", lambda: T - timedelta(hours=1))


def matrix(i, target=False, **changes):
    r = {f: float(i % 5) for f in c.MODEL_FEATURE_COLUMNS}
    r.update(
        game_id=i,
        home_team_id=1,
        away_team_id=2,
        season=2026,
        week=4 if target else 3,
        season_phase="regular",
        kickoff_at=T if target else T - timedelta(days=i),
        matrix_version=c.MATRIX_VERSION,
        game_status="scheduled" if target else "final",
        neutral_site=False,
        is_postseason=False,
        source_fingerprint=f"{i:064x}",
    )
    if not target:
        r[c.TARGET_NAME] = float(i)
    r.update(changes)
    return r


def elo(rows, prospective=False):
    return [
        dict(
            game_id=r["game_id"],
            team_id=r[f"{side}_team_id"],
            opponent_team_id=r[f"{other}_team_id"],
            is_home=side == "home",
            season=r["season"],
            week=r["week"],
            season_phase=r["season_phase"],
            target_kickoff_at=r["kickoff_at"],
            neutral_site=r["neutral_site"],
            feature_version=c.PROSPECTIVE_ELO_VERSION if prospective else c.HISTORICAL_ELO_VERSION,
            source_fingerprint=f"elo-{r['game_id']}-{side}",
            pregame_elo_rating=1510.0 if side == "home" else 1490.0,
        )
        for r in rows
        for side, other in (("home", "away"), ("away", "home"))
    ]


def run(tmp_path, training=None, targets=None, historical=None, prospective=None):
    training = [matrix(1), matrix(2)] if training is None else training
    targets = [matrix(10, True)] if targets is None else targets
    return p.run_from_rows(
        training,
        targets,
        elo(training) if historical is None else historical,
        elo([r for r in targets if r["game_status"] == "scheduled"], True)
        if prospective is None
        else prospective,
        season=2026,
        week=4,
        information_cutoff_at=T - timedelta(hours=2),
        output_dir=tmp_path / "outputs",
        artifact_dir=tmp_path / "artifacts",
    )


def test_exact_features_no_labels_and_frozen_pipeline():
    c.feature_contract()
    assert len(c.FEATURE_COLUMNS) == 122 and c.FEATURE_COLUMNS[:120] == tuple(
        c.MODEL_FEATURE_COLUMNS
    )
    rows = [matrix(10, True)]
    joined = d.join_elo(rows, elo(rows, True), prospective=True)
    x = d.feature_array(joined)
    assert x.dtype == np.float64 and x.shape == (1, 122)
    np.testing.assert_array_equal(x[:, :120], matrix_array(rows))
    np.testing.assert_array_equal(x[:, -2:], [[1510, 1490]])
    assert c.TARGET_NAME not in joined[0]
    changed = [dict(joined[0], target_home_margin=999, games_prior=999, season_games_prior=999)]
    np.testing.assert_array_equal(x, d.feature_array(changed))
    model = build_pipeline()
    assert list(model.named_steps) == ["imputer", "scaler", "ridge"]
    assert model.named_steps["ridge"].alpha == 10 and model.named_steps["ridge"].solver == "svd"
    assert model.named_steps["imputer"].get_params()["keep_empty_features"] is True


@pytest.mark.parametrize("prospective", [False, True])
@pytest.mark.parametrize(
    "field,value",
    [
        ("feature_version", "wrong"),
        ("opponent_team_id", 99),
        ("is_home", False),
        ("is_home", 1),
        ("target_kickoff_at", T + timedelta(seconds=1)),
        ("target_kickoff_at", T.replace(tzinfo=None)),
        ("season", 2025),
        ("season", True),
        ("week", 99),
        ("season_phase", "postseason"),
        ("neutral_site", True),
        ("neutral_site", 0),
        ("source_fingerprint", ""),
        ("pregame_elo_rating", None),
        ("pregame_elo_rating", float("nan")),
        ("pregame_elo_rating", float("inf")),
        ("pregame_elo_rating", True),
        ("game_id", 99),
        ("game_id", True),
        ("team_id", 99),
        ("team_id", True),
    ],
)
def test_join_mutations(prospective, field, value):
    rows = [matrix(10, prospective)]
    context = elo(rows, prospective)
    context[0][field] = value
    with pytest.raises(ValueError):
        d.join_elo(rows, context, prospective=prospective)


@pytest.mark.parametrize("mode", ["missing_home", "missing_away", "duplicate", "wrong_team"])
def test_perspective_population(mode):
    rows = [matrix(10, True)]
    context = elo(rows, True)
    if mode == "missing_home":
        context = context[1:]
    elif mode == "missing_away":
        context = context[:1]
    elif mode == "duplicate":
        context.append(context[0])
    else:
        context[1]["team_id"] = context[0]["team_id"]
    with pytest.raises(ValueError):
        d.join_elo(rows, context, prospective=True)


def test_duplicate_matrix_and_no_fallback():
    r = matrix(10, True)
    with pytest.raises(ValueError, match="Duplicate Matrix"):
        d.join_elo([r, r], elo([r], True), prospective=True)
    with pytest.raises(ValueError):
        d.join_elo([r], [], prospective=True)
    with pytest.raises(ValueError):
        d.feature_array([r])
    with pytest.raises(ValueError):
        d.join_elo([matrix(1)], elo([matrix(1)]), prospective=True)


@pytest.mark.parametrize("offset", [0, 1, 1000000])
def test_cutoff_rejects_equal_and_future(tmp_path, offset):
    with pytest.raises(ValueError, match="strictly before"):
        run(tmp_path, training=[matrix(1, kickoff_at=T + timedelta(microseconds=offset))])
    assert not (tmp_path / "artifacts").exists()


def test_full_week_cutoff_and_overlap(tmp_path):
    early = matrix(9, True, game_status="final", target_home_margin=1)
    later = matrix(10, True, kickoff_at=T + timedelta(days=2))
    result = run(
        tmp_path,
        training=[matrix(1, kickoff_at=T - timedelta(microseconds=1))],
        targets=[later, early],
    )
    assert result.manifest["training_cutoff_at"] == T.isoformat()
    assert result.manifest["target_game_ids"] == [10]
    with pytest.raises(ValueError, match="strictly before"):
        run(tmp_path, training=[early], targets=[later, early])
    with pytest.raises(ValueError, match="overlap"):
        run(tmp_path, training=[matrix(10)])


@pytest.mark.parametrize("status", ["in_progress", "postponed", "cancelled", "unknown"])
def test_unsupported_week_status(tmp_path, status):
    with pytest.raises(ValueError, match="status"):
        run(tmp_path, targets=[matrix(10, True, game_status=status)])


@pytest.mark.parametrize("kind", ["training", "targets"])
def test_empty_populations(tmp_path, kind):
    with pytest.raises(ValueError):
        run(tmp_path, **{kind: []})


@pytest.mark.parametrize("training", [False, True])
def test_fingerprints_order_clocks_and_semantic_mutations(training):
    rows = [matrix(1, not training), matrix(2, not training)]
    joined = d.join_elo(rows, elo(rows, not training), prospective=not training)
    original = d.data_fingerprint(joined, training=training)
    assert original == d.data_fingerprint(list(reversed(joined)), training=training)
    assert original == d.data_fingerprint(
        [dict(r, created_at="later", updated_at="later") for r in joined], training=training
    )
    fields = [
        "source_fingerprint",
        "home_elo_source_fingerprint",
        "away_elo_source_fingerprint",
        "home_pregame_elo_rating",
        "away_pregame_elo_rating",
    ]
    if training:
        fields.append(c.TARGET_NAME)
    for field in fields:
        changed = deepcopy(joined)
        changed[0][field] = (
            changed[0][field] + 1 if isinstance(changed[0][field], float) else "changed"
        )
        assert original != d.data_fingerprint(changed, training=training)
    if not training:
        assert original == d.data_fingerprint(
            [dict(r, target_home_margin=float("nan")) for r in joined], training=False
        )


def test_artifact_roundtrip_and_outputs(tmp_path):
    targets = [
        matrix(12, True, kickoff_at=T + timedelta(days=1)),
        matrix(11, True),
        matrix(10, True),
    ]
    result = run(tmp_path, targets=targets)
    saved = a.load_artifact(result.artifact_path)
    a.validate_artifact(saved)
    assert saved["fitted_raw_feature_count"] == 122
    assert saved["target_game_ids"] == [10, 11, 12]
    assert saved["model_version"] == c.MODEL_VERSION
    manifest = json.loads(result.manifest_path.read_text())
    assert set(manifest) == set(saved) - {"fitted_pipeline"}
    assert manifest["target_data_fingerprint"] == saved["target_data_fingerprint"]
    assert manifest["training_data_fingerprint"] == saved["training_data_fingerprint"]
    rows = d.join_elo(targets, elo(targets, True), prospective=True)
    predictions = a.predict_home_margins(saved, rows)
    assert len(predictions) == 3 and np.isfinite(predictions).all()
    with result.predictions_path.open() as handle:
        csv_rows = list(csv.DictReader(handle))
    assert list(csv_rows[0]) == list(p.PREDICTION_COLUMNS)
    assert [int(r["game_id"]) for r in csv_rows] == [10, 11, 12]
    assert csv_rows[0]["kickoff_at"] == T.isoformat()
    assert "season_2026_week_04" in str(result.artifact_path)
    assert result.artifact_path.name == c.MODEL_VERSION + ".joblib"


@pytest.mark.parametrize(
    "field",
    [
        "model_version",
        "matrix_version",
        "historical_elo_version",
        "prospective_elo_version",
        "target_name",
        "matrix_feature_columns",
        "elo_feature_columns",
        "feature_columns",
        "ridge_alpha",
        "solver",
        "fitted_raw_feature_count",
        "fitted_transformed_feature_count",
        "training_cutoff_at",
        "training_data_fingerprint",
        "target_data_fingerprint",
        "target_rows",
    ],
)
def test_bad_artifact_metadata(tmp_path, field):
    saved = a.load_artifact(run(tmp_path).artifact_path)
    saved[field] = "invalid"
    with pytest.raises(ValueError):
        a.validate_artifact(saved)


@pytest.mark.parametrize("mutation", ["unfitted", "alpha", "solver", "scaler", "imputer", "order"])
def test_bad_pipeline(tmp_path, mutation):
    saved = a.load_artifact(run(tmp_path).artifact_path)
    pipeline = saved["fitted_pipeline"]
    if mutation == "unfitted":
        saved["fitted_pipeline"] = build_pipeline()
    elif mutation == "alpha":
        pipeline.named_steps["ridge"].alpha = 1
    elif mutation == "solver":
        pipeline.named_steps["ridge"].solver = "auto"
    elif mutation == "scaler":
        pipeline.named_steps["scaler"].with_mean = False
    elif mutation == "imputer":
        pipeline.named_steps["imputer"].strategy = "mean"
    else:
        pipeline.steps.reverse()
    with pytest.raises(ValueError):
        a.validate_artifact(saved)


@pytest.mark.parametrize("predictions", [[], [1, 2], [float("nan")], [float("inf")]])
def test_bad_prediction_output(tmp_path, monkeypatch, predictions):
    monkeypatch.setattr(p, "predict_home_margins", lambda *args: predictions)
    with pytest.raises(ValueError, match="Predictions"):
        run(tmp_path)
    assert not (tmp_path / "artifacts").exists()


def test_snapshot_bulk_reads_close_before_fit(tmp_path, monkeypatch):
    engine = MagicMock()
    outer = engine.connect.return_value.__enter__.return_value
    conn = outer.execution_options.return_value
    training, targets = [matrix(1), matrix(2)], [matrix(10, True)]
    calls = []

    def execute(sql, params=None):
        calls.append((str(sql), params))
        result = MagicMock()
        if sql is p.LOAD_WEEK_SQL or sql is p.LOAD_TRAINING_SQL:
            rows = targets if sql is p.LOAD_WEEK_SQL else training
            result.mappings.return_value = [
                {f"c{i}": r.get(f) for i, f in enumerate(DATA_FIELDS)} for r in rows
            ]
        elif sql is d.HISTORICAL_SQL:
            result.mappings.return_value = elo(training)
        elif sql is d.PROSPECTIVE_SQL:
            result.mappings.return_value = elo(targets, True)
        return result

    conn.execute.side_effect = execute

    def build():
        engine.connect.return_value.__exit__.assert_called_once()
        conn.begin.return_value.__exit__.assert_called_once()
        return build_pipeline()

    def clock():
        engine.connect.return_value.__exit__.assert_called_once()
        conn.begin.return_value.__exit__.assert_called_once()
        assert len(calls) == 5
        return T - timedelta(hours=1)

    monkeypatch.setattr(p, "utc_now", clock)

    monkeypatch.setattr(p, "build_pipeline", build)
    p.run_spread_home_margin_elo_v1_prospective(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=tmp_path / "art"
    )
    assert len(calls) == 5
    assert calls[0][0] == "SET TRANSACTION READ ONLY"
    assert all(sql.lstrip().startswith("SELECT") for sql, _ in calls[1:])
    assert "m.kickoff_at < :cutoff" in calls[2][0]
    assert "m.game_status = 'final'" in calls[2][0] and "IS NOT NULL" in calls[2][0]
    assert calls[2][1]["cutoff"] == T
    assert calls[3][1]["version"] == c.HISTORICAL_ELO_VERSION
    assert calls[4][1]["version"] == c.PROSPECTIVE_ELO_VERSION
    outer.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    engine.connect.assert_called_once()
    conn.begin.assert_called_once()


def test_cli(tmp_path, monkeypatch, capsys):
    path = (
        Path(__file__).resolve().parents[3]
        / "scripts/modeling/run_spread_home_margin_elo_v1_prospective.py"
    )
    spec = importlib.util.spec_from_file_location("elo_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = MagicMock()
    factory = MagicMock(return_value=engine)
    runner = MagicMock(return_value=run(tmp_path))
    monkeypatch.setattr(module, "build_engine", factory)
    monkeypatch.setattr(module, "run_spread_home_margin_elo_v1_prospective", runner)
    monkeypatch.setattr(
        sys,
        "argv",
        ["run", "--season", "2026", "--week", "4", "--output-dir", str(tmp_path / "out")],
    )
    module.main()
    runner.assert_called_once_with(
        engine, 2026, 4, output_dir=tmp_path / "out", artifact_dir=c.DEFAULT_ARTIFACT_DIR
    )
    output = capsys.readouterr().out
    assert "Historical Elo version: " + c.HISTORICAL_ELO_VERSION in output
    assert "Prospective Elo version: " + c.PROSPECTIVE_ELO_VERSION in output
    assert "Training rows: 2" in output
    engine.dispose.assert_called_once()
    runner.side_effect = RuntimeError("failure")
    with pytest.raises(RuntimeError):
        module.main()
    assert engine.dispose.call_count == 2
    for args in (["run"], ["run", "--season", "2026", "--week", "4", "--alpha", "1"]):
        monkeypatch.setattr(sys, "argv", args)
        factory.reset_mock()
        with pytest.raises(SystemExit):
            module.main()
        factory.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        dict(target_home_margin=None),
        dict(game_status="scheduled"),
        dict(matrix_version="wrong"),
        dict(kickoff_at=None),
        dict(kickoff_at=T.replace(tzinfo=None)),
    ],
)
def test_bad_training_inputs_fail_closed(tmp_path, changes):
    with pytest.raises(ValueError):
        run(tmp_path, training=[matrix(1, **changes)])


def test_missing_matrix_features_fail_before_fit(tmp_path, monkeypatch):
    target = matrix(10, True)
    del target[c.MODEL_FEATURE_COLUMNS[-1]]
    build = MagicMock()
    monkeypatch.setattr(p, "build_pipeline", build)
    with pytest.raises(ValueError, match="missing logical predictor"):
        run(tmp_path, targets=[target])
    build.assert_not_called()


@pytest.mark.parametrize("predictions", [np.array([np.nan]), np.array([np.inf]), np.array([1, 2])])
def test_artifact_inference_rejects_bad_predictions(tmp_path, monkeypatch, predictions):
    artifact = a.load_artifact(run(tmp_path).artifact_path)
    targets = [matrix(10, True)]
    joined = d.join_elo(targets, elo(targets, True), prospective=True)
    monkeypatch.setattr(
        artifact["fitted_pipeline"].named_steps["ridge"], "predict", lambda x: predictions
    )
    with pytest.raises(ValueError, match="Predictions"):
        a.predict_home_margins(artifact, joined)


def test_missing_matrix_values_keep_frozen_imputation(tmp_path):
    training = [matrix(1), matrix(2)]
    training[0][c.MODEL_FEATURE_COLUMNS[-1]] = None
    saved = a.load_artifact(run(tmp_path, training=training).artifact_path)
    assert saved["fitted_raw_feature_count"] == 122
    assert saved["fitted_transformed_feature_count"] == 123
    a.validate_artifact(saved)


def test_invalid_request_no_connection():
    engine = MagicMock()
    for season, week in ((True, 4), (2026, -1), (2017, 4)):
        with pytest.raises(ValueError):
            p.run_spread_home_margin_elo_v1_prospective(engine, season, week)
    engine.connect.assert_not_called()


def test_target_before_attested_cutoff_is_rejected(tmp_path, monkeypatch):
    # Exercise the defensive bound independently of the full-week minimum helper.
    monkeypatch.setattr(p, "target_week_cutoff", lambda *args: T)
    early = matrix(10, True, kickoff_at=T - timedelta(microseconds=1))
    with pytest.raises(ValueError, match="Target kickoff precedes cutoff"):
        run(tmp_path, targets=[early])
    assert not (tmp_path / "artifacts").exists()


@pytest.mark.parametrize(
    "name,value",
    [
        ("MODEL_FEATURE_COLUMNS", c.MODEL_FEATURE_COLUMNS[:-1]),
        ("ELO_FEATURE_COLUMNS", c.ELO_FEATURE_COLUMNS[:1]),
        ("FEATURE_COLUMNS", c.FEATURE_COLUMNS[:-1]),
        ("FEATURE_COLUMNS", (c.FEATURE_COLUMNS[1], *c.FEATURE_COLUMNS[1:])),
        ("FEATURE_COLUMNS", (*reversed(c.FEATURE_COLUMNS[:120]), *c.FEATURE_COLUMNS[-2:])),
        ("FEATURE_COLUMNS", (*c.FEATURE_COLUMNS[:120], *reversed(c.FEATURE_COLUMNS[-2:]))),
        ("ELO_FEATURE_COLUMNS", tuple(reversed(c.ELO_FEATURE_COLUMNS))),
    ],
)
def test_contract_drift_raises_value_error(monkeypatch, name, value):
    monkeypatch.setattr(c, name, value)
    with pytest.raises(ValueError):
        c.feature_contract()


@pytest.mark.parametrize("field", ["fitted_raw_feature_count", "fitted_transformed_feature_count"])
@pytest.mark.parametrize("value", [122.0, "122", True, 0, -1, 121, 123])
def test_strict_dimension_metadata(tmp_path, field, value):
    artifact = a.load_artifact(run(tmp_path).artifact_path)
    artifact[field] = value
    with pytest.raises(ValueError):
        a.validate_artifact(artifact)


def test_local_week_sql_and_output_contract():
    week_sql = str(d.LOAD_WEEK_SQL)
    where = week_sql.split("WHERE")[1]
    assert "m.matrix_version = :matrix_version" in where
    assert "m.season = :season AND m.week = :week" in where
    assert "game_status" not in where
    assert "ORDER BY m.kickoff_at, m.game_id" in where
    training_where = str(d.LOAD_TRAINING_SQL).split("WHERE")[1]
    assert "m.game_status = 'final'" in training_where
    assert "m.target_home_margin IS NOT NULL" in training_where
    assert "m.kickoff_at < :cutoff" in training_where
    assert "m.season" not in training_where
    assert c.PREDICTION_COLUMNS == (
        "game_id",
        "season",
        "week",
        "kickoff_at",
        "home_team_id",
        "away_team_id",
        "predicted_home_margin",
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(kickoff_at=None),
        dict(kickoff_at=T.replace(tzinfo=None)),
        dict(matrix_version="wrong"),
        dict(season=2025),
        dict(week=True),
    ],
)
def test_local_week_validation(changes):
    with pytest.raises(ValueError):
        d.target_week_cutoff([matrix(10, True, **changes)], 2026, 4)


def test_no_production_asserts_or_v2_dependency():
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(c.feature_contract))
    assert not any(isinstance(node, ast.Assert) for node in ast.walk(tree))
    for path in Path(c.__file__).parent.glob("*.py"):
        assert "spread_home_margin_v2" not in path.read_text()


def test_publication_metadata_and_unchanged_prediction_bytes(tmp_path, monkeypatch):
    first = run(tmp_path / "first")
    monkeypatch.setattr(p, "utc_now", lambda: T - timedelta(minutes=30))
    second = run(tmp_path / "second")
    assert first.predictions_path.read_bytes() == second.predictions_path.read_bytes()
    assert (
        first.manifest["predictions_sha256"]
        == hashlib.sha256(first.predictions_path.read_bytes()).hexdigest()
    )
    cutoff = datetime.fromisoformat(first.manifest["information_cutoff_at"])
    generated = datetime.fromisoformat(first.manifest["prediction_generated_at"])
    assert cutoff.tzinfo == UTC and generated.tzinfo == UTC
    assert cutoff <= generated <= T
    saved = a.load_artifact(first.artifact_path)
    assert json.loads(
        json.dumps({k: v for k, v in saved.items() if k != "fitted_pipeline"})
    ) == json.loads(first.manifest_path.read_text())


@pytest.mark.parametrize("clock", [T - timedelta(hours=3), T + timedelta(microseconds=1)])
def test_invalid_generation_clock_no_files(tmp_path, monkeypatch, clock):
    monkeypatch.setattr(p, "utc_now", lambda: clock)
    with pytest.raises(ValueError, match="Generation"):
        run(tmp_path)
    assert not (tmp_path / "artifacts").exists()


def test_invalid_information_cutoff(tmp_path):
    training, targets = [matrix(1), matrix(2)], [matrix(10, True)]
    with pytest.raises(ValueError, match="Information cutoff"):
        p.run_from_rows(
            training,
            targets,
            elo(training),
            elo(targets, True),
            season=2026,
            week=4,
            information_cutoff_at=T,
            output_dir=tmp_path,
            artifact_dir=tmp_path,
        )
