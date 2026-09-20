"""Versioned predictive and persistence contracts."""

QB_CONTEXT_VERSION = "qb_starter_context_v1"
PREDICTIVE_FEATURE_COLUMNS = (
    "qb1_changed_from_previous_game",
    "qb1_prior_team_games",
    "qb1_prior_season_games",
    "qb1_consecutive_team_games",
    "team_qb1_changes_season_prior",
    "qb1_season_share_prior",
)
FEATURE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "is_home",
    "target_kickoff_at",
    "feature_version",
    "qb1_player_id",
    "qb1_resolution_status",
    "qb1_candidate_count",
    "source_era",
    "source_partition_season",
    "source_snapshot_at",
    "source_history_rows",
    "source_slice_rows",
    "source_max_observed_at",
    "source_fingerprint",
    *PREDICTIVE_FEATURE_COLUMNS,
)
