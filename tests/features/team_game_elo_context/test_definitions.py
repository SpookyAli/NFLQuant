from nfl_quant.features.team_game_elo_context import definitions as d


def test_frozen_contract():
    assert d.VERSION == d.TEAM_GAME_ELO_CONTEXT_VERSION == "team_game_elo_context_v1"
    assert (d.INITIAL_RATING, d.ELO_SCALE, d.K_FACTOR,
            d.HOME_FIELD_ADVANTAGE, d.SEASON_CARRYOVER) == (1500.0, 400.0, 20.0, 65.0, 0.75)
    assert d.REPLAY_START_SEASON == 2018
    assert d.PREDICTORS == ("pregame_elo_rating",)
    assert d.KEY == ("game_id", "team_id", "feature_version")
    assert d.FIELDS == (
        "game_id", "team_id", "opponent_team_id", "season", "season_phase", "week",
        "target_kickoff_at", "is_home", "neutral_site", "feature_version",
        "pregame_elo_rating", "games_prior", "season_games_prior", "source_fingerprint",
    )
    assert d.SOURCE_FIELDS == (
        "game_id", "season", "season_phase", "week", "kickoff_at",
        "home_team_id", "away_team_id", "neutral_site", "game_status",
        "home_score", "away_score",
    )
