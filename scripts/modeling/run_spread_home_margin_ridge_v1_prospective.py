"""Refit frozen Ridge V1 on strictly earlier finals and score a scheduled Matrix V1 week."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin.prospective import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    normalize_target,
    run_spread_home_margin_ridge_v1_prospective,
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
        result = run_spread_home_margin_ridge_v1_prospective(
            engine, season, week, output_dir=args.output_dir, artifact_dir=args.artifact_dir
        )
    finally:
        engine.dispose()
    for label, key in (
        ("Model version", "model_version"),
        ("Matrix version", "matrix_version"),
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
