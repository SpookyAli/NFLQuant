"""Run the frozen operational spread/home-margin champion."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin_champion.definitions import (
    ACTIVE_MODEL_VERSION,
    CHAMPION_CONTRACT_VERSION,
    ROLLBACK_MODEL_VERSION,
)
from nfl_quant.models.spread_home_margin_champion.prospective import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    normalize_target,
    run_spread_home_margin_champion,
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--week", required=True, type=int)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    return parser.parse_args()


def main():
    args = parse_args()
    season, week = normalize_target(args.season, args.week)
    engine = build_engine()
    try:
        result = run_spread_home_margin_champion(
            engine, season, week, output_dir=args.output_dir, artifact_dir=args.artifact_dir
        )
    finally:
        engine.dispose()
    print(f"Champion contract: {CHAMPION_CONTRACT_VERSION}")
    print(f"Active model: {ACTIVE_MODEL_VERSION}")
    print(f"Rollback model: {ROLLBACK_MODEL_VERSION}")
    for label, key in (
        ("Model version", "model_version"),
        ("Matrix version", "matrix_version"),
        ("Historical Elo version", "historical_elo_version"),
        ("Prospective Elo version", "prospective_elo_version"),
        ("Target season", "target_season"),
        ("Target week", "target_week"),
        ("Training cutoff", "training_cutoff_at"),
        ("Training rows", "training_rows"),
        ("Training seasons", "training_seasons"),
        ("Target games", "target_rows"),
        ("Predictions generated", "target_rows"),
    ):
        print(f"{label}: {result.manifest[key]}")
    print(f"Artifact path: {result.artifact_path}")
    print(f"Predictions path: {result.predictions_path}")
    print(f"Manifest path: {result.manifest_path}")


if __name__ == "__main__":
    main()
