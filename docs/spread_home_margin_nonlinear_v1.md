# Spread Nonlinear Baseline V1

The hypothesis is that conservative nonlinear regression can extract additional
home-margin signal from the same predictors as the current champion,
`spread_home_margin_ridge_v1`. The candidate is `spread_home_margin_hgb_v1`.
The earlier `spread_home_margin_ridge_matchup_v2` experiment was not promoted;
its code remains frozen and its 27 interactions are not used or imported here.
This experiment changes only the final estimator. Promotion remains undecided
until the real historical evaluation is observed.

## Experiment status

**Status: evaluated / not promoted — promising experiment**

`spread_home_margin_hgb_v1` was evaluated as a controlled nonlinear-model
experiment against the frozen `spread_home_margin_ridge_v1` champion.

The experiment used the same:

- `game_matrix_v1`
- 120 raw logical predictors
- `target_home_margin`
- 2,227 labeled training games
- 1,960 out-of-fold predictions
- seven expanding-season walk-forward folds
- training-only constant benchmark
- preprocessing contract
- training-data fingerprint

The only material modeling change was replacing the final Ridge estimator with
a fixed `HistGradientBoostingRegressor`.

### Aggregate historical results

| Model | MAE | RMSE |
| --- | ---: | ---: |
| Training-mean benchmark | 11.086999 | 14.280539 |
| Ridge V1 champion | 11.060741 | 14.176556 |
| HGB V1 candidate | 11.021546 | 14.085299 |

HGB improvement versus Ridge:

- MAE: +0.039195
- RMSE: +0.091257

Positive values mean the HGB candidate produced lower error.

The candidate therefore showed a small aggregate improvement, but the gain was
not temporally consistent enough to justify promotion.

## Paired bootstrap assessment

Because V1 and HGB produced predictions for the same 1,960 OOF games, their
errors were compared using a paired bootstrap over individual games.

Definitions:

```text
absolute-error improvement =
    absolute_error_v1 - absolute_error_hgb

squared-error improvement =
    squared_error_v1 - squared_error_hgb
    
## Inputs and fixed pipeline

The exact ordered raw predictor contract is imported as `MODEL_FEATURE_COLUMNS`
from `nfl_quant.models.game_feature_matrix.definitions`: the original 120 logical
predictors, without duplication or feature selection. `GAME_MODEL_MATRIX_VERSION`
and V1's `SPREAD_TARGET` are imported too. The target is `target_home_margin`.
No target, IDs, market fields, or engineered differences/products enter the array.

```python
Pipeline([
    ("imputer", SimpleImputer(strategy="median", add_indicator=True,
                              keep_empty_features=True)),
    ("scaler", StandardScaler()),
    ("hgb", HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.05,
        max_iter=200,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=42,
    )),
])
```

`HGB_PARAMETERS` exposes the fixed versioned configuration as a read-only mapping.
The factory takes fresh preprocessing stages from the frozen V1 pipeline factory
and replaces only Ridge. Scaling is retained for controlled parity even though HGB
does not require it. Native HGB NaN handling is not used: median imputation with
retained empty columns and appended missing indicators precedes scaling. Fitted
width is 120 plus the training-learned indicator count, with no matchup columns.

Early stopping is disabled to avoid an internal validation split. Every fold fits
the fixed 200 iterations. No tuning, parameter search, or CLI estimator overrides
are provided. Other sklearn estimator defaults are recorded through library
versions and validated against the factory on artifact loading.

## Data, temporal evaluation, and references

V1's `load_training_rows`, `prepare_training_rows`, `feature_array`, `target_array`,
and `training_data_fingerprint` are reused. The loader reads only
`models.game_feature_matrix`, selecting current-version final games with non-null
home-margin targets. It restores physical column names to the logical contract.
No raw tables, total-points target, or additional data sources are queried.

The database wrapper opens a repeatable-read, read-only transaction and closes the
connection before fitting. The row-based runner supports synthetic testing without
PostgreSQL. Neither runner writes predictions or models to the database.

V1's expanding-season fold generator is reused. For 2018–2025, seven folds run from
2018 predicting 2019 through 2018–2024 predicting 2025. Training kickoff ranges must
strictly precede test kickoff ranges. There is no random split or shuffle.

Every fold creates an independent HGB pipeline and calls the existing frozen V1
pipeline factory for a fresh Ridge reference. Both receive identical training and
test arrays. Each independently learns imputation, indicators, and scaling solely
from training rows. No prefit champion artifact is loaded. A third predictor is
the mean training home margin, held constant across that fold's test games.

The reports contain per-fold and pooled MAE, RMSE, mean error, mean actual margin,
and mean predicted margin. Errors are prediction minus actual; improvement is
`V1 metric - HGB metric`, so positive means lower HGB error. Pooled metrics are
recomputed from individual OOF predictions, not averaged fold metrics. No expected
game count, historical metric, positive improvement, or promotion decision is
hardcoded. Comparison reports also show per-season MAE and RMSE improvements.

Only after all evaluation succeeds is one new HGB pipeline fitted on every
requested labeled row and saved. No final Ridge artifact is produced.

## Artifact and inference

The artifact stores model/matrix versions, target name, ordered `feature_columns`,
raw count, fixed `hgb_parameters`, training seasons/count/fingerprint, fitted
transformed count, fitted pipeline, Python version, and numpy/scikit-learn/scipy/
joblib versions. It contains no database connection, URL, or secrets. Fingerprinting
retains V1's ordered game/source-fingerprint/target semantics.

Validation rejects incompatible versions, target, ordered feature contract, raw
count, parameters, stage order/types/configuration, unfitted stages, and fitted
dimensions. Only load trusted joblib files.

```python
from nfl_quant.models.spread_home_margin_nonlinear import (
    load_artifact, validate_artifact, predict_home_margins,
)

artifact = load_artifact(
    "artifacts/spread_home_margin_nonlinear_v1/spread_home_margin_hgb_v1.joblib"
)
validate_artifact(artifact)
predictions = predict_home_margins(artifact, logical_matrix_rows)
```

Input mappings supply the original 120 logical predictors. Targets and engineered
fields are not required, so scheduled matrix rows can be scored later. Predictions
are Python floats in input order. An empty input returns an empty list.

## Run and inspect

The implementation is validated with synthetic data only. For the real run, after
configuring the repository's existing database environment:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\python.exe scripts/modeling/run_spread_home_margin_nonlinear_v1.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025
```

These are also the default seasons. `--output-dir` and `--artifact-dir` optionally
override locations. Default outputs are already covered by `.gitignore`:

- `artifacts/spread_home_margin_nonlinear_v1/spread_home_margin_hgb_v1.joblib`:
  final candidate and reproducibility metadata.
- `outputs/models/spread_home_margin_nonlinear_v1/metrics.json`: model/champion/
  matrix versions, target, raw count, HGB settings, requested seasons, folds, and
  pooled `aggregate_oof` metrics.
- `outputs/models/spread_home_margin_nonlinear_v1/manifest.json`: artifact metadata
  without the fitted pipeline, plus target and absolute artifact path.
- `outputs/models/spread_home_margin_nonlinear_v1/comparison.json`: model versions,
  game count, nested `hgb`, `v1`, and `benchmark` aggregate metrics, overall and
  per-season MAE/RMSE improvements; no promotion decision.
- `outputs/models/spread_home_margin_nonlinear_v1/walk_forward_predictions.csv`:
  OOF games sorted by UTC kickoff and game ID, with this ordered contract:

```text
game_id,season,kickoff_at,home_team_id,away_team_id,actual_home_margin,
predicted_home_margin_hgb,error_hgb,absolute_error_hgb,squared_error_hgb,
predicted_home_margin_v1,error_v1,absolute_error_v1,squared_error_v1,
benchmark_predicted_home_margin,benchmark_error
```

Inspect paired pooled and per-season errors, folds and counts, OOF ordering and
membership, and the manifest's training fingerprint/configuration. Counts depend
on the current corpus. Statistical significance and promotion are not inferred by
the code.

## Point-in-time limitations and scope

Fold preprocessing and estimator fitting use training data only. Pregame temporal
correctness is inherited from the upstream rolling feature/matrix pipeline. The
current-source-revision limitation remains: today's reconstructed historical
features are not guaranteed to match every source revision available at the old
prediction timestamp. This experiment does not reconstruct vintage datasets.

There is no hyperparameter tuning, nested CV, weather (roof, temperature, wind),
injury or QB-specific data, rest/travel, market features, totals model, probability
distribution, or calibration. No odds, ATS, EV, Kelly, migrations, or prediction
database tables are added. This fixed candidate is an experiment, not a promoted
replacement for Ridge.

## Promotion decision

**NOT PROMOTED**

Candidate:

`spread_home_margin_hgb_v1`

Champion remains:

`spread_home_margin_ridge_v1`

The nonlinear experiment is retained because it provides useful evidence that
some nonlinear signal may exist in the current feature matrix. However, the
observed gain is small, varies materially by season, and the paired bootstrap
intervals include zero.

No HGB hyperparameter tuning will be performed against these same OOF results.
Doing so would begin using the evaluation history as tuning data.

Future work should prioritize additional pregame predictive information before
revisiting nonlinear model tuning.

The experiment must not replace the Ridge V1 artifact in future inference
workflows unless new independent evidence supports promotion.