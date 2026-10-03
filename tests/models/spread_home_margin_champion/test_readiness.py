from copy import deepcopy
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from nfl_quant.models.game_feature_matrix.definitions import MODEL_FEATURE_COLUMNS
from nfl_quant.models.spread_home_margin.dataset import DATA_FIELDS
from nfl_quant.models.spread_home_margin_champion import readiness as r

CUT = datetime(2026, 10, 2, tzinfo=UTC)


def game(gid, status, kickoff):
    return dict.fromkeys(MODEL_FEATURE_COLUMNS, None) | dict(
        game_id=gid,
        season=2026,
        week=5 if gid != 1 else 4,
        kickoff_at=kickoff,
        home_team_id=1,
        away_team_id=2,
        game_status=status,
        season_phase="regular",
        neutral_site=False,
        matrix_version="game_matrix_v1",
        source_fingerprint="matrix",
        target_home_margin=3 if status == "final" else None,
    )


def pair(game, prospective):
    return [
        dict(
            game_id=game["game_id"],
            team_id=team,
            opponent_team_id=other,
            is_home=home,
            season=game["season"],
            week=game["week"],
            season_phase="regular",
            neutral_site=False,
            target_kickoff_at=game["kickoff_at"],
            feature_version="team_game_elo_prospective_v1"
            if prospective
            else "team_game_elo_context_v1",
            pregame_elo_rating=1500.0,
            source_fingerprint="elo",
        )
        for team, other, home in ((1, 2, True), (2, 1, False))
    ]


def population():
    week = [game(2, "final", CUT), game(3, "scheduled", CUT + timedelta(days=2))]
    train = [game(1, "final", CUT - timedelta(days=7))]
    return [deepcopy(week), week, train, pair(train[0], False), pair(week[1], True)]


def assess(rows):
    return r.assess_readiness(*rows, season=2026, week=5)


def test_ready_contract_cutoff_and_counts():
    report = assess(population())
    assert report.ready and report.violation_count == 0
    assert report.readiness_version == "spread_home_margin_champion_readiness_v1"
    assert report.cutoff_at == CUT
    assert report.final_week_games == report.scheduled_targets == report.training_games == 1
    assert report.historical_elo_rows == report.expected_historical_elo_rows == 2
    assert report.prospective_elo_rows == report.expected_prospective_elo_rows == 2
    assert len(r.elo.feature_contract()["feature_columns"]) == 122
    assert assess([list(reversed(p)) for p in population()]) == report


@pytest.mark.parametrize("index", range(5))
def test_missing_population(index):
    rows = population()
    rows[index] = []
    assert not assess(rows).ready


@pytest.mark.parametrize("index", range(5))
def test_duplicate(index):
    rows = population()
    rows[index].append(deepcopy(rows[index][0]))
    assert not assess(rows).ready


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize(
    "field,value",
    [
        ("kickoff_at", CUT.replace(tzinfo=None)),
        ("home_team_id", 2),
        ("game_id", True),
        ("season_phase", "preseason"),
        ("game_status", "in_progress"),
        ("game_status", "postponed"),
        ("game_status", "cancelled"),
        ("game_status", "unknown"),
        ("neutral_site", None),
    ],
)
def test_invalid_game_metadata(index, field, value):
    rows = population()
    rows[index][0][field] = value
    assert not assess(rows).ready


@pytest.mark.parametrize(
    "field,value",
    [
        ("season", 2025),
        ("week", 6),
        ("kickoff_at", CUT + timedelta(hours=1)),
        ("home_team_id", 9),
        ("away_team_id", 9),
        ("game_status", "scheduled"),
        ("season_phase", "postseason"),
        ("neutral_site", True),
    ],
)
def test_stale_matrix(field, value):
    rows = population()
    rows[1][0][field] = value
    assert assess(rows).matrix_metadata_violations > 0


@pytest.mark.parametrize("delta", [timedelta(0), timedelta(days=3)])
def test_training_clock(delta):
    rows = population()
    rows[2][0]["kickoff_at"] = CUT + delta
    assert assess(rows).clock_violations > 0


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), True])
def test_training_labels(value):
    rows = population()
    rows[2][0]["target_home_margin"] = value
    assert not assess(rows).ready


def test_overlap_and_scheduled_label():
    rows = population()
    rows[2][0]["game_id"] = 3
    assert not assess(rows).ready
    rows = population()
    rows[1][1]["target_home_margin"] = 0
    assert not assess(rows).ready


@pytest.mark.parametrize("index", [3, 4])
@pytest.mark.parametrize(
    "field,value",
    [
        ("team_id", 9),
        ("is_home", False),
        ("opponent_team_id", 9),
        ("season", 2025),
        ("week", 99),
        ("season_phase", "postseason"),
        ("target_kickoff_at", CUT + timedelta(days=8)),
        ("neutral_site", True),
        ("feature_version", "wrong"),
        ("pregame_elo_rating", None),
        ("pregame_elo_rating", float("nan")),
        ("pregame_elo_rating", float("inf")),
        ("source_fingerprint", ""),
        ("game_id", 99),
    ],
)
def test_elo_pair_rejections(index, field, value):
    rows = population()
    rows[index][0][field] = value
    assert not assess(rows).ready


@pytest.mark.parametrize("index", [3, 4])
def test_missing_perspective(index):
    rows = population()
    rows[index].pop()
    report = assess(rows)
    assert not report.ready
    assert (
        getattr(
            report,
            "missing_historical_elo_games" if index == 3 else "missing_prospective_elo_games",
        )
        == 1
    )


@pytest.mark.parametrize("index,item", [(1, 1), (2, 0)])
@pytest.mark.parametrize("value", ["missing", float("inf"), object()])
def test_predictor_contract(index, item, value):
    rows = population()
    if value == "missing":
        del rows[index][item][MODEL_FEATURE_COLUMNS[4]]
    else:
        rows[index][item][MODEL_FEATURE_COLUMNS[4]] = value
    assert assess(rows).predictor_contract_violations > 0


@pytest.mark.parametrize(
    "field",
    [
        "MODEL_VERSION",
        "MATRIX_VERSION",
        "HISTORICAL_ELO_VERSION",
        "PROSPECTIVE_ELO_VERSION",
        "FEATURE_COLUMNS",
    ],
)
def test_drift(monkeypatch, field):
    monkeypatch.setattr(r.elo, field, "drift")
    assert not assess(population()).ready


def test_coverage_counts():
    rows = population()
    rows[1].pop()
    assert assess(rows).missing_matrix_games == 1
    rows = population()
    rows[0].pop()
    assert assess(rows).extra_matrix_games == 1


def test_no_scheduled():
    rows = population()
    for index in (0, 1):
        rows[index][1]["game_status"] = "final"
    assert not assess(rows).ready


def test_snapshot_closed_before_assessment(monkeypatch):
    core, week, train, historical, prospective = population()
    engine = MagicMock()
    outer = engine.connect.return_value.__enter__.return_value
    conn = outer.execution_options.return_value
    statements = []

    def execute(sql, params=None):
        statements.append((str(sql), params))
        if sql is r.LOAD_CORE_WEEK_SQL:
            rows = core
        elif sql is r.data.LOAD_WEEK_SQL or sql is r.data.LOAD_TRAINING_SQL:
            rows = week if sql is r.data.LOAD_WEEK_SQL else train
            rows = [{f"c{i}": row.get(f) for i, f in enumerate(DATA_FIELDS)} for row in rows]
        else:
            rows = prospective if sql is r.data.PROSPECTIVE_SQL else historical
        response = MagicMock()
        response.mappings.return_value = rows
        return response

    conn.execute.side_effect = execute
    original = r.assess_readiness

    def assess_closed(*args, **kwargs):
        engine.connect.return_value.__exit__.assert_called_once()
        conn.begin.return_value.__exit__.assert_called_once()
        return original(*args, **kwargs)

    monkeypatch.setattr(r, "assess_readiness", assess_closed)
    assert r.validate_readiness(engine, 2026, 5).ready
    engine.connect.assert_called_once()
    outer.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    conn.begin.assert_called_once()
    assert len(statements) == 6
    assert statements[0][0] == "SET TRANSACTION READ ONLY"
    assert all(sql.startswith("SELECT ") for sql, _ in statements[1:])
    assert statements[3][1]["cutoff"] == CUT
    conn.commit.assert_not_called()


def test_target_before_cutoff(monkeypatch):
    monkeypatch.setattr(r.data, "target_week_cutoff", lambda *args: CUT + timedelta(days=3))
    assert assess(population()).clock_violations == 1


def test_training_scheduled_rejected():
    rows = population()
    rows[2][0]["game_status"] = "scheduled"
    assert not assess(rows).ready


def test_frozen_report():
    from dataclasses import FrozenInstanceError

    report = assess(population())
    with pytest.raises(FrozenInstanceError):
        report.season = 2027


def test_readiness_never_invokes_model_or_writes(monkeypatch, tmp_path):
    from nfl_quant.models.spread_home_margin import artifact, model
    from nfl_quant.models.spread_home_margin_champion import prospective as champion_runner
    from nfl_quant.models.spread_home_margin_elo_v1 import prospective as elo_runner

    def forbidden(*args, **kwargs):
        raise AssertionError("Model execution or output is forbidden")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(model, "build_pipeline", forbidden)
    monkeypatch.setattr(artifact, "save_artifact", forbidden)
    monkeypatch.setattr(champion_runner, "run_spread_home_margin_champion", forbidden)
    monkeypatch.setattr(elo_runner, "run_spread_home_margin_elo_v1_prospective", forbidden)
    assert assess(population()).ready
    assert not list(tmp_path.iterdir())
