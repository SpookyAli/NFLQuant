"""Stable labels and honest measurement boundaries, independent of workload inputs."""

ACCEPTED_HEAD = "4230e8b8951eacb5a83828c17a6637d44c2231a0"
MERGED_BASE = "cf8e41d3872ba7303f0676462ee44b21809c644c"
SCHEMA_REFERENCE = "8ea40b1635c2"
# Inventory identity recorded by accepted PROF-01 / PR #50; not a newly trusted inventory.
HISTORICAL_ARCHIVE_INVENTORY_SHA256 = (
    "545dc63bc46a242473d10c84f30a15ff7153d5ea6827211e31e4a41e283ce83a"
)

# No diagnostic copy of the resolver. Unobservable internals remain explicitly combined.
STAGES = {
    "S01": ("initialization_imports", "MEASURED", "Worker imports; interpreter startup separate"),
    "S02": ("external_evidence", "MEASURED", "Includes external index construction"),
    "S03": ("external_closure", "COMBINED", "Closure measured; initial indexing in S02"),
    "S04": ("connection_snapshot", "MEASURED", "Connect and protection statements only"),
    "S05": ("pinned_observations", "MEASURED", "Run/observation execute and consumption"),
    "S06": ("raw_stats_verification", "MEASURED", "Aggregate per-record calls; no per-row events"),
    "S07": ("canonical_inventory", "MEASURED", "All mappings and players execute/consumption"),
    "S08": ("direct_depth", "MEASURED", "Initial direct queries, both eras"),
    "S09": ("reverse_depth", "MEASURED", "Initial reverse queries, both eras"),
    "S10": ("depth_verification", "COMBINED", "Adapter measured; compact projection in LOAD"),
    "S11": ("game_team_context", "MEASURED", "Execute/consumption, list copies in LOAD"),
    "S12": ("source_grouping", "COMBINED", "Inside S13; no stable function boundary"),
    "S13": ("synchronization_plan", "MEASURED", "Full build_plan including grouping/filtering"),
    "S14": ("source_snapshot_hash", "COMBINED", "Hash measured; construction in S13"),
    "S15": ("sync_normalization_fingerprint", "MEASURED", "Existing top-level normalization/hash"),
    "S16": ("connected_scope", "MEASURED", "Investigation and candidate-local closure"),
    "S17": ("relational_dependencies", "MEASURED", "Includes FK inventory/RLS checks"),
    "S18": ("basic_raw_references", "MEASURED", "Six existing SQL execute/consume boundaries"),
    "S19": ("historical_pbp", "MEASURED", "Accepted inspector and batch envelopes"),
    "S20": ("classification_report", "COMBINED", "classify measured; report assembly in DISCOVERY"),
    "S21": ("discovery_hash_output", "COMBINED", "Final digest/output measured separately"),
}

SOURCE_FILES = tuple(
    "src/nfl_quant/" + name
    for name in (
        "core/players/synchronization/source.py",
        "core/players/synchronization/plan.py",
        "core/players/remediation/discovery.py",
        "core/players/remediation/evidence.py",
        "core/players/remediation/crosswalk.py",
        "core/players/remediation/repository.py",
        "core/players/remediation/dependencies.py",
        "core/players/remediation/pbp_references.py",
        "core/players/remediation/reachability.py",
        "core/players/remediation/classification.py",
        "core/players/remediation/contracts.py",
        "core/players/remediation/evidence_assertions.py",
        "core/players/remediation/discovery_validation.py",
        "core/players/remediation/plan_contract.py",
        "core/players/remediation/plan_coverage.py",
        "core/players/remediation/plan_evidence.py",
        "ingestion/hashing.py",
        "ingestion/nflverse/pbp_identity_contract.py",
        "ingestion/nflverse/depth_chart_contract.py",
        "ingestion/nflverse/player_stats_contract.py",
        "db/engine.py",
        "config/settings.py",
    )
)

MANIFEST = "nflquant_cp3363_evidence_zwso21b4/qa_evidence_manifest.json"
REPORTS = tuple(f"nflquant_cp3363_batch04_05_gay1fnbm/discovery_run_{n}.json" for n in (1, 2))
