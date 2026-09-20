"""Semantic hashing shared by publisher and independent validator."""

from nfl_quant.features.team_game_qb_context.definitions import FEATURE_FIELDS
from nfl_quant.ingestion.hashing import build_source_record_hash


def context_fingerprint(row, selected_hashes, history):
    """Canonical IDs are semantic; incidental raw/storage IDs and clocks are not."""
    semantic = {
        field: row[field]
        for field in FEATURE_FIELDS
        if field not in ("source_fingerprint", "source_max_observed_at")
    }
    semantic["selected_source_hashes"] = sorted(set(selected_hashes))
    semantic["prior_context"] = sorted(
        [
            (r["game_id"], r["team_id"], r["target_kickoff_at"], r["source_fingerprint"])
            for r in history
        ],
        key=lambda r: (r[2], r[0]),
    )
    return build_source_record_hash(semantic)
