"""Exact identities, output order, and historically owned parameters."""

import ast
from pathlib import Path

from nfl_quant.features.team_game_elo_context import definitions as historical
from nfl_quant.features.team_game_elo_prospective import definitions as d


def test_contract():
    assert d.VERSION == d.TEAM_GAME_ELO_PROSPECTIVE_VERSION == "team_game_elo_prospective_v1"
    assert d.HISTORICAL_ELO_VERSION == historical.VERSION == "team_game_elo_context_v1"
    assert d.VERSION != historical.VERSION
    assert d.PREDICTORS == ("pregame_elo_rating",)
    assert d.KEY == ("game_id", "team_id", "feature_version")
    assert d.GAME_FIELDS == historical.GAME_FIELDS
    assert d.RESULT_FIELDS == ("home_score", "away_score")
    assert d.FIELDS == (
        "game_id",
        "team_id",
        "opponent_team_id",
        "season",
        "season_phase",
        "week",
        "target_kickoff_at",
        "is_home",
        "neutral_site",
        "feature_version",
        "pregame_elo_rating",
        "games_prior",
        "season_games_prior",
        "source_fingerprint",
    )
    expected = dict(
        INITIAL_RATING=1500.0,
        ELO_SCALE=400.0,
        K_FACTOR=20.0,
        HOME_FIELD_ADVANTAGE=65.0,
        SEASON_CARRYOVER=0.75,
        REPLAY_START_SEASON=2018,
    )
    tree = ast.parse(Path(d.__file__).read_text())
    imports = {
        a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == historical.__name__
        for a in n.names
    }
    for name, value in expected.items():
        assert getattr(d, name) == getattr(historical, name) == value
        assert name in imports


def test_checkpoint1_pure_modules_have_no_persistence_imports():
    for filename in ("__init__.py", "definitions.py", "fingerprint.py", "builder.py"):
        path = Path(d.__file__).parent / filename
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            modules = (
                [node.module]
                if isinstance(node, ast.ImportFrom)
                else [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            assert all(
                not any(
                    x in module for x in ("sqlalchemy", "nfl_quant.db", "repository", "publisher")
                )
                for module in modules
            )
