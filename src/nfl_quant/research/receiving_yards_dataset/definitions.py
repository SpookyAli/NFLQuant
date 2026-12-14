"""DR-09 explicit input, model-input, lineage and output schemas."""

from nfl_quant.features.player_pregame_rolling.definitions import AVERAGE_METRICS as AVERAGE_METRICS
from nfl_quant.features.player_pregame_rolling.definitions import RATIO_METRICS as RATIO_METRICS
from nfl_quant.features.player_pregame_rolling.definitions import (
    WINDOW_METRICS,
    WINDOW_SIZES,
)
from nfl_quant.research.player_observations.definitions import EVALUATION_CLASS as EVALUATION_CLASS
from nfl_quant.research.player_observations.definitions import LINEAGE_FIELDS

VERSION = "retrospective_receiving_yards_dataset_v1"
LABEL_FIELD = "label_receiving_yards"
SPLIT_FIELDS = ("training_end_at", "validation_end_at")
PARTITIONS = ("TRAIN", "VALIDATION", "TEST")
MATURITY_FIELDS = (
    "game_id",
    "parent_research_fingerprint",
    "is_final",
    "statistics_final",
    "evidence_reference",
)
MATURITY_EXCLUSION_REASONS = ("MISSING_MATURITY_EVIDENCE", "GAME_NOT_FINAL", "STATISTICS_NOT_FINAL")
MODEL_INPUT_FIELDS = tuple(
    field
    for window in WINDOW_SIZES
    for field in (f"{window}_games", *(f"{window}_{name}" for name in WINDOW_METRICS))
)
ANALYTICAL_FIELDS = tuple(f"{window}_{name}" for window in WINDOW_SIZES for name in WINDOW_METRICS)
COVERAGE_FIELDS = tuple(f"{window}_games" for window in WINDOW_SIZES)
EVIDENCE_ID_FIELDS = (
    "game_mapping_evidence_ids",
    "player_mapping_evidence_ids",
    "team_mapping_evidence_ids",
)
OBSERVATION_REFERENCE_FIELDS = (
    "game_id",
    "player_id",
    "team_id",
    "kickoff_at",
    *LINEAGE_FIELDS,
    "maturity_evidence_reference",
)
MATURITY_EXCLUDED_FIELDS = (*OBSERVATION_REFERENCE_FIELDS, "exclusion_reason")
ROW_FIELDS = (
    "game_id",
    "player_id",
    "team_id",
    "season",
    "season_phase",
    "week",
    "target_kickoff_at",
    "partition",
    "evaluation_class",
    "dataset_version",
    *LINEAGE_FIELDS,
    *EVIDENCE_ID_FIELDS,
    "target_maturity_evidence_reference",
    *MODEL_INPUT_FIELDS,
    LABEL_FIELD,
    "history_lineage",
)
COUNT_FIELDS = (
    "accepted_dr08_observations",
    "dr08_excluded_observations",
    "maturity_eligible_observations",
    "maturity_excluded_observations",
    "dataset_rows",
    "unique_players",
    "unique_games",
    "rows_by_season",
    "rows_by_partition",
    "exclusions_by_reason",
    "observed_zero_label_count",
    "negative_label_count",
)
HISTORY_COVERAGE_FIELDS = (
    "cold_start_rows",
    "rows_with_1_2_prior",
    "rows_with_3_4_prior",
    "rows_with_at_least_5_prior",
    "undefined_feature_counts",
)
REPORT_FIELDS = (
    "dataset_version",
    "evaluation_class",
    "parent_research_fingerprint",
    "model_input_fields",
    "label_field",
    "split_configuration",
    "rows",
    "maturity_exclusions",
    "maturity_evidence",
    "counts",
    "history_coverage",
    "upstream_coverage",
    "identity_verification",
    "maturity_verification",
    "dataset_fingerprint",
)
