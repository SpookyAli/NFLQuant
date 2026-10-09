"""Evaluate persisted publications against canonical finals in a read-only snapshot."""

import argparse

from sqlalchemy.exc import SQLAlchemyError

from nfl_quant.db.engine import build_engine
from nfl_quant.predictions.prospective_evaluation.runner import EvaluationScope, run_evaluation


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model-name", "model-version", "target-name"):
        parser.add_argument(f"--{name}", required=True)
    for name in ("season", "week"):
        parser.add_argument(f"--{name}", required=True, type=int)
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        scope = EvaluationScope(**vars(args))
        engine = build_engine()
        try:
            result = run_evaluation(engine, scope)
        finally:
            engine.dispose()
    except SQLAlchemyError:
        print("Database evaluation failed")
        return 1
    except ValueError as exc:
        print(f"Evaluation failed: {exc}")
        return 1
    print("PROSPECTIVE EVALUATION V1")
    for name, value in vars(args).items():
        print(f"{name}: {value}")
    print(f"Publications: {result.total_publications}")
    for name in (
        "evaluable_count",
        "not_final_yet_count",
        "not_prospectively_published_count",
        "unsupported_target_count",
        "invalid_final_result_count",
    ):
        print(f"{name}: {getattr(result, name)}")
    if result.metrics is None:
        print("Metrics: not available — no evaluable publications")
    else:
        print("Publication-level metrics")
        for name in ("count", "mae", "rmse", "bias"):
            print(f"{name}: {getattr(result.metrics, name)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
