"""DR-08 pinned source projections, exclusion precedence and report schemas."""

from nfl_quant.features.player_game_usage.definitions import STAT_FIELDS

VERSION = "pinned_research_observations_v1"
EVALUATION_CLASS = "RETROSPECTIVE_RESEARCH"
SNAPSHOT_FIELDS = (
    "source_id",
    "source_partition_season",
    "ingestion_run_id",
    "dataset_name",
    "status",
    "source_row_count",
)
MEMBERSHIP_FIELDS = (
    "source_id",
    "source_partition_season",
    "ingestion_run_id",
    "raw_player_stats_id",
    "observed_at",
)
RAW_FIELDS = (
    "raw_player_stats_id",
    "source_id",
    "source_partition_season",
    "ingestion_run_id",
    "season",
    "week",
    "season_type",
    "source_game_id",
    "source_player_id",
    "source_team",
    *STAT_FIELDS,
    "source_record_hash",
    "first_observed_at",
)
PROVENANCE_FIELDS = ("mapping_snapshot_id", "resolver_version", "evidence_sha256")
MAPPING_FIELDS = {
    "game": ("source_id", "external_id", "game_id", "verified", "evidence_id"),
    "player": ("namespace", "external_id", "player_id", "verified", "unaffected", "evidence_id"),
    "team": (
        "source_id",
        "external_id",
        "team_id",
        "valid_from",
        "valid_to",
        "verified",
        "evidence_id",
    ),
}
GAME_FIELDS = (
    "game_id",
    "season",
    "season_phase",
    "week",
    "kickoff_at",
    "home_team_id",
    "away_team_id",
)
SOURCE_PHASES = {"REG": "regular", "POST": "postseason", "PRE": "preseason"}
HASH_VALIDATION_MODES = ("payload_verified", "signed_zero_compatible", "reference_only")
EXCLUSION_REASONS = (
    "ANONYMOUS_PLAYER",
    "MISSING_PLAYER_MAPPING",
    "CONFLICTING_PLAYER_IDENTITY",
    "AFFECTED_PLAYER_IDENTITY",
    "UNVERIFIED_PLAYER_MAPPING",
    "MISSING_GAME_MAPPING",
    "CONFLICTING_GAME_IDENTITY",
    "UNVERIFIED_GAME_MAPPING",
    "MISSING_GAME_METADATA",
    "MISSING_TEAM_MAPPING",
    "CONFLICTING_TEAM_IDENTITY",
    "UNVERIFIED_TEAM_MAPPING",
    "TEAM_MAPPING_OUT_OF_RANGE",
    "UNSUPPORTED_SOURCE_PHASE",
    "SEASON_PHASE_MISMATCH",
    "GAME_TEAM_MISMATCH",
    "NONREGULAR_SEASON",
)
LINEAGE_FIELDS = (
    "source_id",
    "source_partition_season",
    "selected_ingestion_run_id",
    "raw_player_stats_id",
    "raw_ingestion_run_id",
    "source_record_hash",
    "hash_validation",
    "source_game_id",
    "source_player_id",
    "source_team",
    "source_season_type",
    "source_first_observed_at",
    "source_observed_at",
    "raw_ingested_at",
    "mapping_snapshot_id",
    "mapping_inputs_fingerprint",
)
ACCEPTED_FIELDS = (
    "game_id",
    "player_id",
    "team_id",
    "season",
    "season_phase",
    "week",
    "kickoff_at",
    *STAT_FIELDS,
    *LINEAGE_FIELDS,
    "game_mapping_evidence_ids",
    "player_mapping_evidence_ids",
    "team_mapping_evidence_ids",
    "evaluation_class",
    "research_contract_version",
)
EXCLUDED_FIELDS = (
    *LINEAGE_FIELDS,
    "season",
    "week",
    *STAT_FIELDS,
    "exclusion_reason",
    "evaluation_class",
    "research_contract_version",
)
REPORT_FIELDS = (
    "research_contract_version",
    "evaluation_class",
    "accepted_observations",
    "excluded_observations",
    "counts",
    "snapshots",
    "mapping_provenance",
    "mapping_inputs_fingerprint",
    "snapshot_reconciled",
    "upstream_coverage",
    "identity_verification",
    "research_fingerprint",
)
