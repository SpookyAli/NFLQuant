"""Storage aliases, bounded writes, CLI baselines, and audit regression coverage."""

import importlib.util
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.game_feature_matrix.builder import build_matrix_row as build_v1
from nfl_quant.models.game_feature_matrix.definitions import MATRIX_STORAGE_NAMES
from nfl_quant.models.game_feature_matrix_v2 import builder, publisher, repository, validation
from nfl_quant.models.game_feature_matrix_v2.definitions import MATRIX_FIELDS_V2
from nfl_quant.models.spread_home_margin_qb_ablation.dataset import paired_arrays


def script(name):
    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location(
        name, root / "scripts" / "modeling" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference(source):
    return build_v1(**{k: source[k] for k in ("game", "home", "away", "result", "pair_count")})


def test_read_aliases_and_version_boundaries(v2_source_factory):
    row = builder.build_matrix_row(**v2_source_factory())
    connection = MagicMock()
    raw = {f"c{i}": row[f] for i, f in enumerate(MATRIX_FIELDS_V2)}
    raw.update(created_at=row["source_max_updated_at"], updated_at=row["source_max_updated_at"])
    connection.execute.return_value.mappings.return_value = [raw]
    restored = repository.load_stored_matrix(connection, season=2018)
    for logical in MATRIX_STORAGE_NAMES:
        assert restored[0][logical] == row[logical]
    statement, params = connection.execute.call_args.args
    assert params == {"version": "game_matrix_v2", "season": 2018}
    assert "AS c" in str(statement)
    assert "qb1_player_id" not in str(statement)


def test_source_join_preserves_absent_and_extra_pairs(monkeypatch, v2_source_factory):
    source = v2_source_factory()
    pbp = {k: source[k] for k in ("game", "home", "away", "result", "pair_count")}
    monkeypatch.setattr(repository, "load_pbp_sources", lambda c, **kw: [pbp])
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value = [source["home_qb"]]
    read = repository.load_matrix_sources(connection, season=2018)
    assert read[0]["away_qb"] is None and read[0]["qb_pair_count"] == 1
    assert connection.execute.call_args.args[1]["version"] == "qb_starter_context_v1"
    connection.execute.return_value.mappings.return_value = [source["home_qb"], source["home_qb"]]
    with pytest.raises(ValueError, match="Duplicate"):
        repository.load_matrix_sources(connection, season=2018)


def test_physical_batches_stay_below_parameter_limit(v2_source_factory):
    template = builder.build_matrix_row(**v2_source_factory())
    rows = [{**template, "game_id": i} for i in range(repository.MAX_BATCH_SIZE + 1)]
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0
    assert repository.upsert_matrix_rows(connection, rows) == 0
    assert connection.execute.call_count == 2
    assert all(len(call.args[1]) <= 60000 for call in connection.execute.call_args_list)


@pytest.mark.parametrize("name", ["home", "away", "home_qb", "away_qb"])
def test_invalid_source_timestamp_reported(v2_source_factory, name):
    source = v2_source_factory()
    row, v1 = builder.build_matrix_row(**source), reference(source)
    source[name]["updated_at"] = None
    report = validation.validate_matrix([source], [row], [v1])
    assert any("timestamp invalid" in v["violation"] for v in report["violations"])


def test_missing_reference_and_wrong_qb_provenance_fail(v2_source_factory):
    source = v2_source_factory()
    row = builder.build_matrix_row(**source)
    assert validation.validate_matrix([source], [row], [])["parity_violations"]
    row["qb_context_feature_version"] = "wrong"
    with pytest.raises(ValueError, match="provenance"):
        paired_arrays([row])


@pytest.mark.parametrize("status", ["missing", "ambiguous"])
def test_unresolved_qb_rows_and_qb_only_parity(v2_source_factory, status):
    source = v2_source_factory()
    source["home_qb"]["qb1_resolution_status"] = status
    row = builder.build_matrix_row(**source)
    assert row["home_qb1_prior_team_games"] is None
    row["away_qb1_prior_team_games"] = 50
    assert not validation.validate_parity([reference(source)], [row])


def test_season_failure_rolls_back_current_transaction(monkeypatch, v2_source_factory):
    source = v2_source_factory()
    invalid = {**source, "home_qb": None}
    monkeypatch.setattr(
        publisher, "load_matrix_sources", lambda c, season: [source if season == 2018 else invalid]
    )
    write = MagicMock(return_value=1)
    monkeypatch.setattr(publisher, "upsert_matrix_rows", write)
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    with pytest.raises(ValueError, match="Missing"):
        publisher.publish_game_model_matrix_v2(engine, [2018, 2019], 500)
    assert write.call_count == 1
    assert connection.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_validator_cli_noop_and_failed_parity(monkeypatch, tmp_path, v2_source_factory, capsys):
    module = script("validate_game_model_matrix_v2")
    source = v2_source_factory()
    row, v1 = builder.build_matrix_row(**source), reference(source)
    row["updated_at"] = row["source_max_updated_at"]
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    monkeypatch.setattr(module, "load_matrix_sources", lambda c, **kw: [source])
    monkeypatch.setattr(module, "load_stored_matrix", lambda c, **kw: [row])
    monkeypatch.setattr(module, "load_v1", lambda c, **kw: [v1])
    path = tmp_path / "baseline.json"
    monkeypatch.setattr(
        "sys.argv", ["validate", "--seasons", "2018", "--write-baseline", str(path)]
    )
    module.main()
    assert path.exists()
    assert str(connection.execute.call_args.args[0]) == "SET TRANSACTION READ ONLY"
    monkeypatch.setattr("sys.argv", ["validate", "--seasons", "2018", "--baseline", str(path)])
    module.main()
    assert "V2 no-op changes: 0" in capsys.readouterr().out
    row["updated_at"] += timedelta(seconds=1)
    with pytest.raises(SystemExit):
        module.main()
    assert "V2 no-op changes: 1" in capsys.readouterr().out
    monkeypatch.setattr(module, "load_v1", lambda c, **kw: [])
    with pytest.raises(SystemExit):
        module.main()


def test_publication_cli_and_experiment_defaults(monkeypatch, tmp_path):
    module = script("publish_game_model_matrix_v2")
    engine = MagicMock()
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    publish = MagicMock(
        return_value=publisher.GameModelMatrixPublicationResult(
            "game_matrix_v2", "pregame", 1, 1, 1, 0, 0
        )
    )
    monkeypatch.setattr(module, "publish_game_model_matrix_v2", publish)
    monkeypatch.setattr("sys.argv", ["publish", "--seasons", "2018", "--batch-size", "12"])
    module.main()
    publish.assert_called_once_with(engine, [2018], 12)
    module = script("run_spread_home_margin_qb_ablation")
    monkeypatch.setattr(module, "build_engine", lambda: engine)
    run = MagicMock(return_value=({}, {}))
    monkeypatch.setattr(module, "run_ablation", run)
    monkeypatch.setattr("sys.argv", ["run", "--output-dir", str(tmp_path)])
    module.main()
    run.assert_called_once_with(engine, list(range(2018, 2026)), output_dir=tmp_path)
    monkeypatch.setattr("sys.argv", ["run", "--alpha", "1"])
    with pytest.raises(SystemExit):
        module.main()
