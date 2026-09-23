"""Evaluate fixed HGB against frozen V1 using a read-only matrix snapshot."""

import argparse
from pathlib import Path

from nfl_quant.db.engine import build_engine
from nfl_quant.models.spread_home_margin.definitions import (
    DEFAULT_SEASONS,
    normalize_training_seasons,
)
from nfl_quant.models.spread_home_margin_nonlinear.definitions import (
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUTPUT_DIR,
)
from nfl_quant.models.spread_home_margin_nonlinear.runner import run_spread_home_margin_nonlinear


def parse_args() -> argparse.Namespace:
    """Parse only seasons/output locations; fixed model settings are not tuning knobs."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", nargs="+", type=int, default=list(DEFAULT_SEASONS))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    return parser.parse_args()


def main() -> None:
    """Print paired metrics without making significance or performance claims."""

    args = parse_args()
    seasons = normalize_training_seasons(args.seasons)
    engine = build_engine()
    try:
        result = run_spread_home_margin_nonlinear(
            engine, seasons, output_dir=args.output_dir, artifact_dir=args.artifact_dir
        )
    finally:
        engine.dispose()
    metrics, oof = result.metrics, result.metrics["aggregate_oof"]
    print("\nSPREAD NONLINEAR BASELINE V1\n")
    print(f"Model version:         {metrics['model_version']}")
    print(f"Champion reference:    {metrics['v1_model_version']}")
    print(f"Matrix version:        {metrics['matrix_version']}")
    print(f"Raw predictors:        {metrics['raw_feature_count']}")
    print("\nHGB configuration:")
    for name, value in metrics["hgb_parameters"].items():
        display = str(value).lower() if isinstance(value, bool) else value
        print(f"{name.replace('_', ' ')}: {display}")
    print(f"Labeled games:         {result.training_rows}")
    print(f"Walk-forward folds:    {len(metrics['folds'])}")
    for name, label in (("mae", "MAE"), ("rmse", "RMSE")):
        print(f"\nHGB OOF {label}: {oof[name]:.6f}")
        print(f"V1 OOF {label}: {oof[f'v1_{name}']:.6f}")
        print(f"{label} improvement: {oof[f'{name}_improvement_vs_v1']:.6f}")
    print(f"\nBenchmark MAE: {oof['benchmark_mae']:.6f}")
    print(f"Benchmark RMSE: {oof['benchmark_rmse']:.6f}")
    for label, path in (
        ("Artifact", result.artifact_path),
        ("Metrics", result.metrics_path),
        ("Predictions", result.predictions_path),
        ("Comparison", result.comparison_path),
        ("Manifest", result.manifest_path),
    ):
        print(f"{label}: {path}")


if __name__ == "__main__":
    main()
