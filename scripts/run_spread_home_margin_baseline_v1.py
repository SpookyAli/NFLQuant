"""Run the fixed Ridge home-margin baseline; database access is read-only."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin.definitions import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEASONS,
    normalize_training_seasons,
)
from nfl_quant.models.spread_home_margin.runner import run_spread_home_margin_baseline


def parse_args() -> argparse.Namespace:
    """Parse seasons and output locations; alpha is not a tuning option."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=list(DEFAULT_SEASONS))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    return parser.parse_args()


def main() -> None:
    """Read labeled history, evaluate expanding folds, refit, and print neutral metrics."""

    args = parse_args()
    seasons = normalize_training_seasons(args.seasons)
    engine = build_engine()
    try:
        result = run_spread_home_margin_baseline(
            engine, seasons, output_dir=args.output_dir, artifact_dir=args.artifact_dir
        )
    finally:
        engine.dispose()
    metrics, oof = result.metrics, result.metrics["aggregate_oof"]
    print("\nSPREAD / HOME MARGIN BASELINE V1\n")
    print(f"Model version:         {metrics['model_version']}")
    print(f"Matrix version:        {metrics['matrix_version']}")
    print(f"Target:                {metrics['target']}")
    print(f"Predictors:            {metrics['feature_count']}")
    print(f"Ridge alpha:           {metrics['ridge_alpha']}")
    print(f"Training seasons:      {', '.join(map(str, seasons))}")
    print(f"Labeled games:         {result.training_rows}")
    print(f"Walk-forward folds:    {len(metrics['folds'])}")
    print(f"\nOOF MAE:               {oof['mae']:.6f}")
    print(f"OOF RMSE:              {oof['rmse']:.6f}")
    print(f"OOF mean error:        {oof['mean_error']:.6f}")
    print(f"\nBenchmark MAE:         {oof['benchmark_mae']:.6f}")
    print(f"Benchmark RMSE:        {oof['benchmark_rmse']:.6f}")
    print(f"\nArtifact:\n{result.artifact_path}")
    print(f"\nMetrics:\n{result.metrics_path}")
    print(f"\nPredictions:\n{result.predictions_path}")
    print(f"\nManifest:\n{result.manifest_path}")


if __name__ == "__main__":
    main()
