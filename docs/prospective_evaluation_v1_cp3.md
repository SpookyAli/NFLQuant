# Prospective Evaluation V1 — CP3

`run_evaluation(engine, EvaluationScope(...))` reads persisted ledger publications
and canonical results using CP2 in one REPEATABLE READ transaction with
`SET TRANSACTION READ ONLY`. It closes the connection before CP1 evaluation and
aggregation. No model is rerun, and no ledger/result/evaluation data is written.

```powershell
python scripts/predictions/run_prospective_evaluation_v1.py `
  --model-name spread_home_margin_v2 `
  --model-version spread_home_margin_ridge_matchup_v2 `
  --season 2026 --week 5 --target-name target_home_margin
```

All five scope filters are explicit. Unsupported requested targets fail before
database access. The immutable batch includes scope, total publications, every
CP2 eligibility count, optional CP1 metrics, and ordered CP1 evaluation records.
Ordering is season, week, game_id, information_cutoff_at, publication_key.

Metrics are **publication-level**, never deduplicated by game or selected by latest
cutoff. Error is predicted minus actual; MAE is mean absolute error, RMSE is the
square root of mean squared error, and bias is mean signed error. CP1 computes
all formulas without rounding. Post-kickoff publications and non-final/invalid
results remain excluded; unsupported incidental candidates are counted.

Empty queries and batches with no eligible publications succeed with metrics=None
and an explicit no-metrics message. Success returns 0; application/domain or
database failures return 1; argparse failures return 2. The engine is disposed
on both successful and failed runs. Database exceptions are reported without
connection details. Text stdout is the only output; no persistence or reports
are created.
