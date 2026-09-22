# Spread Home Margin — Rest Context Ablation V1

## Status

Pre-registered before observing live experiment results.

Experiment version:

`spread_home_margin_rest_context_ablation_v1`

This document freezes the experimental design before the first historical
model run.

No model conclusion, promotion decision, or observed metric is recorded in
this section.

---

## Goal

Measure whether the frozen Rest Context V1 representation adds incremental
predictive signal for NFL home scoring margin beyond the existing frozen
Game Matrix V1 predictors.

This is a controlled information ablation.

The experiment changes the information available to the estimator while
keeping the estimator architecture, preprocessing, folds, targets, and
evaluation methodology fixed.

---

## Research question

Does adding Rest Context V1 to the frozen 120-predictor spread baseline
improve out-of-fold home-margin prediction under the same frozen Ridge
architecture?

The result applies only to:

- Rest Context V1
- this representation
- this historical cohort
- this frozen linear Ridge setup

A negative result must not be interpreted as evidence that rest, schedule
compression, fatigue, or recovery are generally non-predictive.

---

## Data versions

Game matrix:

`game_matrix_v1`

Rest context:

`team_game_rest_context_v1`

The experiment must not mutate either source.

No Game Matrix V3 is created.

---

## Historical cohort

Cohort name:

`primary_canonical_chronology`

Requested seasons:

2018-2025

Walk-forward OOF test seasons:

2019-2025

Temporal standard:

`current canonical core.game event chronology; no historical schedule-revision reconstruction`

All eligible labeled Game Matrix V1 games must have exactly two matching
Rest Context V1 rows:

- one home team row
- one away team row

Missing or duplicate expected Rest Context rows are integrity failures.

There is no source-coverage exclusion cohort.

---

## Rest Context cold starts

Cold starts are valid semantic observations and must remain in the experiment.

For a cold-start team row:

- `rest_hours_since_previous_kickoff = NULL`
- `short_rest_flag = NULL`
- `extended_rest_flag = NULL`
- `games_in_prior_14_days = 0`
- `games_in_prior_21_days = 0`

The NULL values must not be converted manually to zero.

They are passed as missing values into the frozen training-fold preprocessing
pipeline.

The existing `SimpleImputer` may impute them and may create missing
indicators.

Cold starts must not be excluded from either CONTROL or TREATMENT.

---

## CONTROL

CONTROL is exactly the original frozen Game Matrix V1 predictor contract.

Raw feature count:

120

Use exactly:

`MODEL_FEATURE_COLUMNS`

No Rest Context fields are included.

No QB Context fields are included.

No Availability / Injuries fields are included.

No market fields are included.

---

## TREATMENT

TREATMENT contains exactly:

CONTROL + 10 ordered Rest Context fields

Raw feature count:

130

Rest fields are ordered home first, then away.

Exact additional feature order:

1. `home_rest_hours_since_previous_kickoff`
2. `home_short_rest_flag`
3. `home_extended_rest_flag`
4. `home_games_in_prior_14_days`
5. `home_games_in_prior_21_days`
6. `away_rest_hours_since_previous_kickoff`
7. `away_short_rest_flag`
8. `away_extended_rest_flag`
9. `away_games_in_prior_14_days`
10. `away_games_in_prior_21_days`

No other Rest metadata or provenance fields are predictors.

In particular, do not use:

- previous game ID
- previous kickoff timestamp
- target kickoff timestamp
- source fingerprint
- team IDs
- opponent IDs
- season
- week
- home/away orientation fields beyond the already frozen Game Matrix contract

---

## Frozen estimator

CONTROL and TREATMENT each receive a fresh instance of the same frozen
pipeline for every fold.

Pipeline:

`SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)`

then:

`StandardScaler()`

then:

`Ridge(alpha=10.0, solver="svd")`

No estimator change is allowed.

No hyperparameter tuning is allowed.

No post-result tuning is allowed.

No treatment-specific preprocessing is allowed.

All preprocessing is fit on the training fold only.

---

## Walk-forward validation

Use expanding-season temporal validation.

For each fold:

training seasons must occur strictly before the test season.

The latest training kickoff must be strictly earlier than the earliest test
kickoff.

Expected test seasons:

2019
2020
2021
2022
2023
2024
2025

CONTROL and TREATMENT must use exactly the same training and test games.

Predictions must be paired by game.

---

## Target

Target:

`target_home_margin`

Definition inherited from Game Matrix V1:

home score minus away score.

No alternative target is permitted in this experiment.

---

## Metrics

Primary aggregate OOF metrics:

CONTROL MAE
CONTROL RMSE
TREATMENT MAE
TREATMENT RMSE

Improvement convention:

`positive = CONTROL error - TREATMENT error`

Therefore:

positive MAE improvement means TREATMENT is better.

positive RMSE improvement means TREATMENT is better.

Per-season results are descriptive and cannot independently promote the
treatment.

---

## Paired bootstrap

Use the same frozen paired bootstrap convention used by the previous context
ablations.

Resamples:

20,000

Seed:

42

Confidence level:

95%

Method:

paired game-level percentile bootstrap

For each OOF game compute:

CONTROL absolute error minus TREATMENT absolute error

and:

CONTROL squared error minus TREATMENT squared error

Both arms must use the same sampled game indices in every bootstrap
resample.

Report:

MAE improvement mean
MAE improvement 95% CI
MSE improvement mean
MSE improvement 95% CI

Do not bootstrap CONTROL and TREATMENT independently.

---

## Promotion gate

The treatment is promotion-eligible only if ALL four conditions hold on the
aggregate OOF population:

1. aggregate MAE improvement > 0
2. aggregate RMSE improvement > 0
3. paired MAE-improvement 95% CI lower bound > 0
4. paired MSE-improvement 95% CI lower bound > 0

Failure of any condition means the treatment is not promotion-eligible under
this experiment.

Promotion eligibility does not automatically replace the production model.

The result must be reviewed before any production change.

The gate must not be modified after observing results.

---

## Experiment fingerprint

Create a deterministic experiment fingerprint over the exact joined
population.

It must include, per ordered eligible game:

game ID
Game Matrix semantic source fingerprint
home Rest Context semantic source fingerprint
away Rest Context semantic source fingerprint
ordered Rest Context predictor values
target home margin

It must also identify:

experiment version
Rest Context version

Database persistence clocks must not participate.

Input row order must not change the fingerprint.

---

## Database access

The live runner must read Game Matrix V1 and Rest Context V1 from one
database snapshot.

Isolation:

`REPEATABLE READ`

Transaction mode:

`READ ONLY`

The experiment performs no database writes.

---

## Expected artifacts

Output root:

`outputs/experiments/spread_home_margin_rest_context_ablation_v1/primary_canonical_chronology/`

Artifacts:

`metrics.json`

`manifest.json`

`walk_forward_predictions.csv`

Generated experiment outputs remain outside source control.

No fitted production model artifact is created.

---

## Manifest requirements

The manifest must record:

experiment version
cohort name
temporal standard
Game Matrix version
Rest Context version
CONTROL feature count and ordered columns
TREATMENT feature count and ordered columns
Rest Context ordered columns
Ridge alpha
solver
preprocessing contract
requested seasons
OOF seasons
OOF game count
population summary
cold-start policy
bootstrap resamples
bootstrap seed
experiment data fingerprint
Python version
relevant library versions
promotion policy

---

## Interpretation boundaries

This experiment evaluates whether the five Rest Context V1 variables per team,
when added to the frozen baseline and consumed by the frozen Ridge pipeline,
provide useful incremental predictive information.

It does not establish whether rest or fatigue matters in general.

Possible future representations may include richer nonlinear schedule effects,
travel interactions, rest differentials, time-zone effects, venue effects, or
other schedule context.

Those require separate pre-registered experiments.

Rest Context V1 remains reusable canonical feature infrastructure regardless
of the result of this ablation.

---

## Out of scope

This experiment does not implement or evaluate:

QB Context
Availability / Injuries
combined context treatments
Game Matrix V3
venue context
travel distance
time-zone travel
altitude
weather
market lines
spread pricing
EV
Kelly
Totals
Player Props
parlays
model tuning
production promotion

---

## Execution freeze

Before the first live run, the following must be true:

- feature contract tests pass
- dataset join tests pass
- walk-forward evaluation tests pass
- runner/promotion tests pass
- Ruff passes
- full repository tests pass
- dependency check passes
- `git diff --check` passes

Only after this document and the implementation are frozen may the historical
2018-2025 experiment be executed.

Observed results must be added later in a clearly separated realized-results
section without rewriting this pre-registration.

## Realized Results

The first live experiment run completed successfully after the pre-registered
implementation and temporal-validation bugfix were frozen.

### Population

Historical seasons:

2018-2025

OOF test seasons:

2019-2025

OOF games:

1960

CONTROL raw predictors:

120

TREATMENT raw predictors:

130

CONTROL transformed predictors:

228

TREATMENT transformed predictors:

244

The additional transformed columns are consistent with the ten Rest Context
raw predictors plus missing indicators created from the six nullable
home/away Rest fields.

### Aggregate OOF

CONTROL:

- MAE: 11.06074135802531
- RMSE: 14.176556215118117

TREATMENT:

- MAE: 11.181421910124666
- RMSE: 14.352924458886879

Improvement convention:

`positive = CONTROL error - TREATMENT error`

Observed improvement:

- MAE: -0.1206805520993548
- RMSE: -0.1763682437687617

The Rest Context treatment therefore performed worse on both aggregate
metrics.

### Paired Bootstrap

Configuration:

- resamples: 20,000
- seed: 42
- confidence level: 95%
- method: paired game-level percentile

MAE improvement:

- mean: -0.12068055209935437
- 95% CI: [-0.19429580545135908, -0.04714417969022359]

Mean squared error improvement:

- mean: -5.031694402109068
- 95% CI: [-7.583022631686294, -2.552295811979677]

Both confidence intervals are fully below zero.

### Season Direction

Test seasons:

7

TREATMENT had lower MAE in:

2 of 7 seasons

TREATMENT had lower RMSE in:

0 of 7 seasons

The two positive MAE seasons were small improvements and did not correspond
to RMSE improvements.

### Promotion Gate

All four pre-registered promotion conditions failed:

- aggregate MAE improvement > 0: false
- aggregate RMSE improvement > 0: false
- paired MAE-improvement 95% CI lower bound > 0: false
- paired MSE-improvement 95% CI lower bound > 0: false

Promotion eligible:

false

No model is promoted.

### Interpretation

Under the frozen Ridge architecture, adding the five Rest Context V1
variables per team to the original 120-predictor Game Matrix V1 did not
provide useful incremental predictive signal and degraded aggregate OOF
performance.

This result is specific to:

- Rest Context V1
- this direct feature representation
- this historical cohort
- the frozen Ridge architecture

It must not be interpreted as evidence that rest, fatigue, recovery, or
schedule compression are generally unimportant.

Rest Context V1 remains reusable canonical feature infrastructure.

Future experiments involving rest differentials, nonlinear interactions,
travel interactions, or alternative estimators require separate
pre-registration.