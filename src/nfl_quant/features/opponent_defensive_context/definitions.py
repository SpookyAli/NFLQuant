"""PA-05 explicit input projections, reused metric definitions and output schema."""

from nfl_quant.features.player_game_usage.definitions import RATIO_METRICS as USAGE_RATIOS
from nfl_quant.features.player_game_usage.definitions import STAT_FIELDS
from nfl_quant.features.player_pregame_rolling.definitions import CONTEXT_FIELDS, WINDOW_SIZES
from nfl_quant.features.team_game_pregame_pbp.definitions import RATIO_METRICS as PBP_RATIOS

OPPONENT_DEFENSIVE_CONTEXT_VERSION = "opponent_defensive_context_v1"
POSITION_GROUPS = ("WR", "TE", "RB", "FB", "QB", "UNKNOWN")
GAME_FIELDS = (
    "game_id",
    "home_team_id",
    "away_team_id",
    "season",
    "season_phase",
    "kickoff_at",
    "completed_at",
    "available_at",
)
PREDICTION_CONTEXT_FIELDS = (
    *CONTEXT_FIELDS,
    "opponent_team_id",
    "position_group",
    "position_available_at",
)
COLLECTIVE_METRICS = {
    **{
        name: formula
        for name, formula in PBP_RATIOS.items()
        if name.startswith("defense_") or name == "neutral_dropback_rate_faced"
    },
    "defense_dropbacks_faced_per_game": ("defense_dropbacks_faced", ()),
    "defense_designed_rushes_faced_per_game": ("defense_designed_rushes_faced", ()),
}
EPA_FIELD = "defense_epa_allowed_total"
COLLECTIVE_COUNT_FIELDS = tuple(
    sorted(
        {
            field
            for numerator, denominators in COLLECTIVE_METRICS.values()
            for field in (numerator, *denominators)
            if field != EPA_FIELD
        }
    )
)
SOURCE_FIELDS = (
    "game_id",
    "team_id",
    "opponent_team_id",
    "available_at",
    "source",
    "coverage_complete",
)
COLLECTIVE_FIELDS = (*SOURCE_FIELDS, "feature_version", *COLLECTIVE_COUNT_FIELDS, EPA_FIELD)
POSITIONAL_FIELDS = (*SOURCE_FIELDS, "position_group", *STAT_FIELDS)
POSITIONAL_AVERAGES = {f"avg_{field}_allowed": field for field in STAT_FIELDS}
POSITIONAL_RATIOS = {
    "catch_rate_allowed": USAGE_RATIOS["catch_rate"],
    "yards_allowed_per_target": USAGE_RATIOS["yards_per_target"],
    "yards_allowed_per_reception": USAGE_RATIOS["yards_per_reception"],
    "yards_allowed_per_carry": USAGE_RATIOS["yards_per_carry"],
}
METADATA_FIELDS = (
    "game_id",
    "player_id",
    "team_id",
    "opponent_team_id",
    "season",
    "season_phase",
    "position_group",
    "target_kickoff_at",
    "information_cutoff_at",
    "position_available_at",
    "feature_version",
    "source_feature_version",
)
FEATURE_FIELDS = (
    *METADATA_FIELDS,
    *(
        field
        for window in WINDOW_SIZES
        for field in (
            f"{window}_games",
            f"{window}_collective_games",
            f"{window}_positional_games",
            *(f"{window}_{metric}" for metric in COLLECTIVE_METRICS),
            *(f"{window}_{metric}" for metric in (*POSITIONAL_AVERAGES, *POSITIONAL_RATIOS)),
        )
    ),
)
