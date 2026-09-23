# Spread / Home Margin Baseline V1

This baseline predicts **home scoring margin**:
`target_home_margin = home_score - away_score`. A prediction of +4.2 projects the
home team to win by 4.2 points; -3.1 projects the away team to win by 3.1 points.
It is not an ATS model. No market spread, cover probability, or betting-line
evaluation is used. No totals model is trained.

Versioned settings are defined once in application code:

- `SPREAD_HOME_MARGIN_BASELINE_VERSION = "spread_home_margin_ridge_v1"`
- `SPREAD_TARGET = "target_home_margin"`
- `RIDGE_ALPHA = 10.0`

## Source and predictor boundary

The loader reads **only models.game_feature_matrix**, filtered by the existing
`GAME_MODEL_MATRIX_VERSION`, final status, non-null home margin, and requested
seasons. It loads the existing logical `MODEL_FEATURE_COLUMNS` in their declared
order: exactly **120 raw predictors**. Short SELECT aliases and the existing
`MATRIX_STORAGE_NAMES` mapping handle the two physical PostgreSQL column names;
the model and inference API expose logical names only.

Identifiers, season, week, kickoff, and upstream fingerprint are metadata, not
predictors. The home-margin target is separate. The query never selects
target_total_points, raw scores, market lines, odds, or raw/source feature tables.
All datasets and exported predictions are ordered by `(kickoff_at, game_id)`.
Duplicate game IDs and non-timezone-aware kickoff values are rejected.

In-memory training also filters out scheduled, unlabeled, wrong-version, and
unrequested-season rows. Every requested season must have labeled rows. Missing
logical predictor keys are errors; explicit None/NaN values are allowed. Boolean
predictors convert to 0.0/1.0; other real numeric predictors convert to float64.
Numeric strings, complex/object values, and +/- infinity are rejected. Targets
must be finite numeric labels; boolean labels are rejected.

## Fixed model and preprocessing

Every fit constructs a fresh sklearn Pipeline:

1. `SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)`
2. `StandardScaler()`
3. `Ridge(alpha=10.0, solver="svd")`

The SVD solver is explicitly chosen for a deterministic dense baseline. There is
no hyperparameter tuning. Imputation, missing indicators, scaling, and Ridge are
all fit **inside each training fold**. The stored matrix is never changed.
Entirely missing training columns are retained by the imputer (zero-filled under
this configuration). Indicators are learned from training missingness, so the
transformed feature count can exceed 120 and may differ by fold. Raw input always
has exactly the same 120-column contract.

## Expanding-season walk-forward

Normalize requested seasons into sorted unique values and require at least two.
For `[s0, s1, ..., sn]`, fold i trains on `[s0, ..., s(i-1)]` and tests only `si`.
The standard 2018–2025 run has seven folds: 2018→2019 through 2018–2024→2025.
Nothing is shuffled or randomly split. Test data do not fit preprocessing, Ridge,
or the comparator mean. Only requested seasons are included; nonconsecutive
requested seasons are permitted. Empty requested seasons fail explicitly.

As an additional chronological invariant, the latest training kickoff must be
strictly earlier than the earliest test kickoff. Overlapping season date ranges
are rejected rather than silently permitting future games in training.

The comparator is one constant per fold: mean home margin among that fold's
training rows. It is not estimated from test labels. Changing test labels can
change evaluation metrics but cannot change fitted models or comparator values.

Each fold records training seasons, test season, n_train, n_test, model metrics,
and the comparator prediction/metrics. No performance superiority is assumed.

## Metrics and OOF outputs

For each prediction, `error = prediction - actual`:

- MAE = mean(abs(error)).
- RMSE = sqrt(mean(error squared)).
- Mean error = mean(error); positive means overprediction of home margin.
- Mean actual margin and mean predicted margin are also reported.

The same metrics apply to the training-mean comparator. Aggregate OOF metrics are
computed from **all individual test predictions concatenated across folds**, not
an unweighted average of fold metrics. The first requested season supplies
training data but has no OOF predictions. Aggregate `games` counts test games only.
Metrics JSON uses lowercase keys (`mae`, `rmse`, `benchmark_mae`, etc.).

Each CSV row has exactly:

```text
game_id
season
kickoff_at
home_team_id
away_team_id
actual_home_margin
predicted_home_margin
error
absolute_error
squared_error
benchmark_predicted_home_margin
benchmark_error
```

CSV dates are UTC ISO timestamps. Results describe predictive error only; they
do not establish betting profitability or model quality by themselves.

## Separate final refit and provenance

Only after all walk-forward evaluation succeeds, a **new pipeline** is fit on all
labeled rows from all requested seasons. This is the saved future-inference
artifact. The standard corpus is expected to contain 2,227 rows, but the code
reports actual loaded counts and never hardcodes that count. A failed evaluation
does not fit a final model or write artifacts/reports.

Training provenance is SHA-256 of compact UTF-8 JSON:
`[[game_id, source_fingerprint, float(target_home_margin)], ...]`, sorted by
`(kickoff_at, game_id)`. Game membership, upstream semantic-hash changes, and
label changes affect the fingerprint. Database row IDs, created_at, and updated_at
do not. The fingerprint relies on the matrix's semantic source hash for predictor
corrections; it is not a claim of historical revision availability.

## Artifacts and public inference

Default artifact:
`artifacts/spread_home_margin_baseline_v1/spread_home_margin_ridge_v1.joblib`.
The joblib object is a dictionary containing model_version, matrix_version,
target_name, feature_columns (ordered tuple), ridge_alpha, training_seasons,
training_rows, training_data_fingerprint, fitted_pipeline, python_version, and
exact numpy/scikit-learn/scipy/joblib versions. No connections or DB URLs are saved.

Only load trusted joblib artifacts: deserialization uses Python pickle semantics.
Loading validates model/matrix versions, target, feature order, alpha, pipeline
configuration, and fitted raw predictor count. For reproducibility, retain the
recorded library versions alongside the artifact; binary artifacts are not promised
portable across arbitrary sklearn versions.

```python
from nfl_quant.models.spread_home_margin import load_artifact, predict_home_margins

artifact = load_artifact(
    "artifacts/spread_home_margin_baseline_v1/spread_home_margin_ridge_v1.joblib"
)
# Each mapping supplies all logical MODEL_FEATURE_COLUMNS, with None for missing values.
# No target column is required; extra labels/metadata are ignored as predictors.
margins = predict_home_margins(artifact, matrix_rows)
```

Inference returns one Python float per input row, in input order. An empty input
returns an empty list. Scheduled rows may be scored without labels. Predictions
are not persisted to PostgreSQL.

Default report directory: `outputs/models/spread_home_margin_baseline_v1/`:

- `metrics.json`: versions, target, fixed alpha, raw feature count, requested
  seasons, per-fold summaries, and pooled OOF metrics.
- `walk_forward_predictions.csv`: every test game, in deterministic time/ID order.
- `manifest.json`: versions, target, feature contract, alpha, training seasons/count,
  data fingerprint, absolute artifact path, and library/Python versions.

Repeated runs replace the named outputs. Use separate output/artifact directories
to retain multiple runs. Both default roots are already gitignored. Unit tests
write synthetic artifacts/reports only to pytest temporary directories.

## Dependencies and commands

Added explicit runtime requirements:

```text
numpy>=2.4,<2.5
scikit-learn>=1.8,<1.9
joblib>=1.5.3,<1.6
```

Python 3.14 support is documented in the upstream
[NumPy release information](https://numpy.org/news/),
[scikit-learn 1.8 release notes](https://scikit-learn.org/dev/whats_new/v1.8.html),
and [joblib release notes](https://joblib.readthedocs.io/en/latest/CHANGES.html).
No pandas dependency is added. SciPy and threadpoolctl are sklearn dependencies.

Install/update the project environment:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

When explicitly ready to read the real historical matrix, run:

```powershell
python scripts/modeling/run_spread_home_margin_baseline_v1.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025
```

Optional output overrides:

```powershell
python scripts/modeling/run_spread_home_margin_baseline_v1.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025 --output-dir outputs/models/spread_home_margin_baseline_v1 --artifact-dir artifacts/spread_home_margin_baseline_v1
```

The runner reads in a repeatable-read, read-only transaction, closes the connection,
then evaluates and writes local outputs. It performs no database mutation and
requires no migration. Inspect metrics.json, the individual OOF CSV, and manifest
together; the final artifact is fit on more data than the first OOF fold model.

## Known V1 limitations

There are no opponent-adjusted ratings beyond the upstream unadjusted team context,
Elo/power ratings, injuries, QB-specific inputs, weather, rest/travel, market
features, hyperparameter tuning, feature selection, probability distributions,
or calibration. A single linear Ridge baseline may underperform the training-mean
comparator; neither direction is a test invariant.

The upstream game-order PIT guarantee is inherited: history precedes each target
game. Historical data reflect currently observed source revisions, so the model
does **not** claim source-revision historical availability safety. Performance
here is a baseline evaluation, not walk-forward trading or market-relative validation.
