# Spread Home Margin Availability Ablation V1

Experiment version: `spread_home_margin_availability_ablation_v1`.
Availability feature version: `team_game_availability_v1`.

## Question and scope

Does Availability / Injuries V1 add incremental home-margin predictive value beyond
the original frozen Game Matrix V1 predictors under the frozen Ridge architecture?

This is an Availability-only controlled experiment. It reads existing tables and
joins them in memory. No migration or Matrix V3 is needed, and no matrix, Availability,
QB Context or frozen model implementation is changed. No QB Context predictors,
market data, feature engineering, tuning, final production refit or model artifact
is included. No automatic promotion occurs.

**No predictive conclusion exists until the live experiment is run.** Implementation
tests use synthetic fixtures; they are not evidence of historical predictive value.

## Frozen predictors

CONTROL is exactly the original ordered 120 `MODEL_FEATURE_COLUMNS` from
`game_feature_matrix.definitions`, with `matrix_version=game_matrix_v1`.

TREATMENT is those identical 120 columns followed by exactly these 18 columns:

```text
home_listed_player_count
home_report_status_known_count
home_report_out_count
home_report_doubtful_count
home_report_questionable_count
home_practice_status_known_count
home_practice_dnp_count
home_practice_limited_count
home_practice_full_count
away_listed_player_count
away_report_status_known_count
away_report_out_count
away_report_doubtful_count
away_report_questionable_count
away_practice_status_known_count
away_practice_dnp_count
away_practice_limited_count
away_practice_full_count
```

The appended columns are generated from the frozen ordered
`team_game_availability.definitions.PREDICTORS`: all nine home fields, then all nine
away fields. Treatment raw feature count is 138. Runtime count/uniqueness checks and
explicit contract tests guard drift.

Coverage, time basis, source row counts, selected-player diagnostics, schema era,
source times, fingerprints, player IDs, injury descriptions, position and QB Context
are not predictors. They cannot enter the arrays through additional input columns.

## Complete-case paired population

The baseline median imputer adds missingness indicators. Allowing null Availability
blocks would let the treatment learn source coverage rather than injury information.
Therefore cohort eligibility is resolved before either arm is fit. Both arms use
identical game IDs, order and targets; the treatment's first 120 values are exactly
the control array. Legitimate missingness in the original Matrix V1 predictors stays
under the frozen pipeline. Availability's appended 18 values must all be finite
numeric values; booleans, strings, null, NaN and infinity are not accepted.

For every labeled final Matrix V1 game in the requested seasons, both Availability
rows must exist exactly once. Validate game/team/opponent IDs, orientation, exact
aware kickoff and feature version. Duplicate, absent, wrong-team, wrong-version or
otherwise inconsistent joins fail instead of disappearing from the population.

Explicit `missing_source` and `no_eligible_pregame_rows` exclude a game from both
arms. Present rows with nonfinite/nonnumeric predictors also exclude the game, with
the offending fields recorded. Unknown coverage states and forbidden historical
time bases fail the run. Missing data is never converted to zero.

`exclusions.csv` records season, game_id, team_side, coverage_status,
source_time_basis and reason. If both sides fail eligibility, both are recorded;
manifest excluded-game counts deduplicate game IDs within each season/reason.
Reason totals can overlap, so they are not summed to infer total excluded games.
Coverage/time-basis distributions count team rows before eligibility filtering.
An entirely empty eligible season fails evaluation rather than silently skipping a
pre-registered fold. Matrix V1's existing labeled-final selection is unchanged.

## PRIMARY: strict source-clock cohort

Requested seasons: 2018-2024. OOF test seasons: 2019-2024.
Output/cohort name: `primary_strict`.

Both sides must have `coverage_status=present` and
`source_time_basis=source_modified`, with nine finite non-null predictors each.
Historical `observed_at` and `week_aligned_backfill` are forbidden for these years.
Explicit missing-source rows use their own `missing_source` basis and are excluded.

2018-2024 uses **source-modification-time filtering over retained source records**.
This does not establish a complete historical revision archive or first publication
time. Only this PRIMARY cohort can support a future promotion consideration.

## SENSITIVITY: 2025 historical backfill

Requested seasons: 2018-2025. OOF test seasons: 2019-2025.
Output/cohort name: `sensitivity_2025_backfill`.
Temporal label: `non_strict_week_aligned_sensitivity`.

2018-2024 eligibility is unchanged from PRIMARY. For 2025, both sides must be
present with `source_time_basis=week_aligned_backfill` and complete finite predictors.
2025 `source_modified` or `observed_at` rows are not accepted in this cohort.

2025 sensitivity uses **non-strict week-aligned backfill**. The combined sensitivity
cohort is not strict PIT. It is reported separately and cannot override or rescue
the PRIMARY conclusion. No aggregate combines the two cohorts' metrics.

## Architecture and temporal evaluation

Each arm gets a fresh independently fit instance of the existing frozen pipeline
for every expanding-season fold:

```python
SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
StandardScaler()
Ridge(alpha=10.0, solver="svd")
```

All preprocessing is fitted on that fold's training rows only. No global imputation,
global scaling, parameter search, feature selection, interactions, alternate
estimator or random split is used. Availability complete cases cannot create new
Availability missingness indicators. Original Matrix V1 missingness may increase
transformed feature counts; raw counts remain 120 and 138.

Each fold trains on all preceding requested seasons and tests the next season.
Require `max(train kickoff_at) < min(test kickoff_at)`. No shuffle is used.
Every eligible test game gets exactly one prediction from each arm. Duplicate OOF
game IDs, missing predictions, extra predictions and nonfinite predictions fail.

Per-fold reports include training seasons, test season, n_train/n_test, raw and
transformed feature counts, both MAE/RMSE values and improvements. Aggregate metrics
pool individual OOF games rather than averaging season metrics. Per-season direction
counts are descriptive, not a post-hoc tuning rule.

Prediction CSV includes identifiers, season, kickoff, teams, actual home margin,
both predictions, signed errors (prediction minus actual), absolute/squared errors,
and absolute/squared error improvements. Improvement is always:

**positive = CONTROL error - TREATMENT error**

For aggregate MAE/RMSE this means control metric minus treatment metric.

## Paired bootstrap

Use the QB-ablation statistical convention: 20,000 paired game-level percentile
resamples, seed 42, 95% confidence intervals. Each resample uses common OOF game
indices for both arms. Bootstrap the paired absolute-error and squared-error
differences, reporting their observed means and 2.5/97.5 percentiles. The second
interval is for mean squared error improvement, not RMSE improvement.

CONTROL and TREATMENT are never resampled independently. No season-clustered or
multiple-testing adjustment is claimed by this game-level bootstrap.

## Pre-registered future promotion gate

Availability may only be considered in a later separate milestone if PRIMARY
satisfies all four conditions:

1. Aggregate MAE improvement > 0.
2. Aggregate RMSE improvement > 0.
3. Paired MAE-improvement 95% CI lower bound > 0.
4. Paired MSE-improvement 95% CI lower bound > 0.

If any condition fails, Availability is not promotion-eligible under this frozen
experiment. Passing all four permits later consideration, not automatic promotion.
Per-season consistency is descriptive. Sensitivity cannot rescue PRIMARY. These
criteria must not change after seeing live results. No promotion decision exists.

## Read-only snapshot and reproducibility

The runner opens one READ ONLY / REPEATABLE READ transaction, loads labeled Matrix
V1 and Availability V1 consistently, then closes the snapshot before fitting.
`--cohort all` loads the union of seasons once and computes two separate cohorts.
There are no database writes or final production fits.

Default gitignored output layout:

```text
outputs/experiments/spread_home_margin_availability_ablation_v1/
  primary_strict/
    metrics.json
    manifest.json
    walk_forward_predictions.csv
    exclusions.csv
  sensitivity_2025_backfill/
    metrics.json
    manifest.json
    walk_forward_predictions.csv
    exclusions.csv
```

Each manifest records experiment/cohort identity and temporal standard, source
versions, exact ordered feature lists/counts, Ridge/preprocessing settings, requested
and test seasons, eligible/excluded populations and reasons, coverage/time-basis
counts, OOF count, bootstrap settings, Python and numpy/scikit-learn/scipy/joblib
versions, and the pre-registered promotion policy. All requested cohorts are
validated/evaluated before output files are created; reruns overwrite the selected
cohort's four reports. Use a separate output directory to retain prior reports.

The SHA-256 experiment-data fingerprint includes each eligible game ordered by
kickoff and game ID: game_id, Matrix source_fingerprint, home Availability
source_fingerprint, away Availability source_fingerprint and target_home_margin.
It therefore identifies Availability source state as well as Matrix inputs/labels;
the existing Matrix-only training fingerprint is insufficient.

## Future live commands (not run during implementation)

Run from the repository root with its Python 3.14 environment.

PRIMARY:

```powershell
.venv\Scripts\python.exe scripts/modeling/run_spread_home_margin_availability_ablation.py --cohort primary
```

Separate sensitivity:

```powershell
.venv\Scripts\python.exe scripts/modeling/run_spread_home_margin_availability_ablation.py --cohort sensitivity
```

Both from one snapshot, with an explicit output directory:

```powershell
.venv\Scripts\python.exe scripts/modeling/run_spread_home_margin_availability_ablation.py --cohort all --output-dir outputs/experiments/spread_home_margin_availability_ablation_v1
```

The default cohort is `all`. These commands write local experiment reports only.
No predictive conclusion or promotion follows from the implementation itself.

## Realized live results

The results below were observed only after the experimental design and promotion
gate had been frozen. The pre-registered design language above is preserved as the
record of that prior specification; this section records the subsequent live results.

### PRIMARY STRICT

Cohort:

- `primary_strict`.
- Requested seasons: 2018-2024.
- OOF test seasons: 2019-2024.
- Temporal standard: source-modification-time filtering over retained source records.

Feature contract:

- CONTROL raw predictors: 120.
- TREATMENT raw predictors: 138.
- Availability predictors: 18.
- No QB Context predictors.

Population:

- OOF games: 1,661.
- Experiment fingerprint:
  `fc30ddf9e174530fa66f262f28d9b02979c6bfee602b69c4ddeac21e36c6e64a`.

Population by season:

| Season | Matrix games | Eligible | Excluded |
|---|---:|---:|---:|
| 2018 | 267 | 266 | 1 |
| 2019 | 267 | 267 | 0 |
| 2020 | 269 | 267 | 2 |
| 2021 | 285 | 285 | 0 |
| 2022 | 284 | 281 | 3 |
| 2023 | 285 | 277 | 8 |
| 2024 | 285 | 284 | 1 |

Exclusion reasons:

| Season | Reason | Excluded games |
|---|---|---:|
| 2018 | missing_source | 1 |
| 2020 | missing_source | 1 |
| 2020 | no_eligible_pregame_rows | 1 |
| 2022 | missing_source | 3 |
| 2023 | missing_source | 8 |
| 2024 | missing_source | 1 |

Aggregate OOF:

| Arm | MAE | RMSE |
|---|---:|---:|
| CONTROL | 11.204929220549575 | 14.341760258870568 |
| TREATMENT | 11.334489265283809 | 14.615504300137056 |

Improvement convention: **positive = CONTROL error - TREATMENT error**.

- Observed MAE improvement: -0.12956004473423377.
- Observed RMSE improvement: -0.27374404126648777.

Paired bootstrap: 20,000 resamples, seed 42.

| Improvement | Mean | 95% CI |
|---|---:|---|
| MAE | -0.12956004473423274 | [-0.24842747521029562, -0.011800358181277185] |
| Mean squared error | -7.926878624405572 | [-12.055845775710523, -3.8667446202912474] |

Season direction:

- Treatment better MAE in 2 of 6 OOF seasons.
- Treatment better RMSE in 1 of 6 OOF seasons.

**PRIMARY promotion-gate result: FAILED.**

All four pre-registered conditions failed:

1. Aggregate MAE improvement > 0: **FAILED**.
2. Aggregate RMSE improvement > 0: **FAILED**.
3. MAE bootstrap CI lower bound > 0: **FAILED**.
4. MSE bootstrap CI lower bound > 0: **FAILED**.

**Availability V1 is NOT promotion-eligible under this frozen experiment.**

The nine frozen aggregate Availability V1 counts, represented as 18 home/away
predictors, did not add useful incremental home-margin signal under the frozen
Ridge V1 architecture and complete-case strict historical cohort. This result does
not establish that injuries do not matter.

### NON-STRICT 2025 SENSITIVITY

Cohort:

- `sensitivity_2025_backfill`.
- Requested seasons: 2018-2025.
- OOF test seasons: 2019-2025.
- Temporal standard: `non_strict_week_aligned_sensitivity`.

2025 is not strict PIT and cannot change the PRIMARY promotion decision.

Population:

- OOF games: 1,946.
- Experiment fingerprint:
  `19c092ff560189e9516d9bb68b311a7b7d050b942ddbf37d57ef77be37bc5834`.
- 2025 matrix games: 285.
- 2025 eligible games: 285.
- 2025 excluded games: 0.

Aggregate OOF:

| Arm | MAE | RMSE |
|---|---:|---:|
| CONTROL | 11.072032511012951 | 14.176572536133241 |
| TREATMENT | 11.185393200150685 | 14.412315868092017 |

Improvements, using the same CONTROL minus TREATMENT convention:

- MAE: -0.11336068913773367.
- RMSE: -0.23574333195877628.

Paired bootstrap:

| Improvement | Mean | 95% CI |
|---|---:|---|
| MAE | -0.11336068913773259 | [-0.2163142848350431, -0.009475582140487444] |
| Mean squared error | -6.739639809409611 | [-10.32632848635814, -3.2095576047991266] |

Season direction:

- Treatment better MAE in 2 of 7 seasons.
- Treatment better RMSE in 2 of 7 seasons.

2025 fold:

| Arm | MAE | RMSE |
|---|---:|---:|
| CONTROL | 10.297501161748636 | 13.172694434844 |
| TREATMENT | 10.316450869673082 | 13.16587282918906 |

- MAE improvement: -0.01894970792444539.
- RMSE improvement: +0.006821605654939944.

The non-strict sensitivity reproduced the aggregate negative pattern. The very
small mixed 2025 fold result does not alter the PRIMARY conclusion.

### Final interpretation boundary

- No production model was promoted.
- Game Matrix V1 was not changed.
- Game Matrix V2 was not changed.
- QB Context was not changed.
- Availability / Injuries V1 remains reusable canonical data infrastructure.
- These results do not establish that player injuries are non-predictive.
- This experiment only evaluates the frozen aggregate-count representation under
  the frozen linear Ridge architecture.
- Future richer injury representations must be separate pre-registered experiments,
  not post-hoc modifications of this experiment.
