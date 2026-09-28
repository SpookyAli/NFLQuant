# Spread Home Margin — Elo Context Ablation V1

## Status

**Pre-registered before observing live experiment results.**

Experiment version: `spread_home_margin_elo_context_ablation_v1`.

This document freezes the experiment before implementation and live execution.
No CONTROL/TREATMENT metrics have been observed for this experiment, and no
promotion conclusion is known. No methodology may be changed after observing
results. This document creates no experiment implementation or outputs.

## Goal and research question

Measure whether the frozen Team Game Elo Context V1 pregame rating representation
adds incremental predictive signal for NFL home scoring margin beyond the existing
frozen Game Matrix V1 predictors.

This is a controlled information ablation. Only the information available to the
estimator changes. Estimator architecture, preprocessing, temporal folds, target,
evaluation metrics, bootstrap procedure, and promotion gate remain fixed.

Does adding the two team-perspective pregame Elo ratings from
`team_game_elo_context_v1` to the frozen 120-predictor spread baseline improve
out-of-fold home-margin prediction under the same frozen Ridge architecture?

The result applies only to Team Game Elo Context V1, this exact two-feature
representation, the 2018–2025 historical cohort, and the frozen
Ridge(alpha=10) linear architecture. A negative result does not establish that
opponent-adjusted team strength or Elo-like ratings are generally non-predictive.

## Authorities and source versions

Conventions follow these frozen contracts; prior realized experiment results
are not incorporated into this preregistration:

- [Spread baseline](spread_home_margin_baseline_v1.md)
- [Rest ablation](spread_home_margin_rest_context_ablation_v1.md)
- [Availability ablation](spread_home_margin_availability_ablation_v1.md)
- [Venue / Travel ablation](spread_home_margin_venue_travel_context_ablation_v1.md)
- [Combined pregame ablation](spread_home_margin_combined_pregame_context_ablation_v1.md)
- [Elo feature preregistration](team_game_elo_context_v1.md)
- [Elo feature validation](team_game_elo_context_v1_validation.md)

| Contract | Frozen value |
| --- | --- |
| Game Matrix | `game_matrix_v1` |
| Elo Context | `team_game_elo_context_v1` |
| Baseline model | `spread_home_margin_ridge_v1` |
| Target | `target_home_margin` |
| Cohort | `primary_canonical_chronology` |

The experiment must not mutate either source, create a new Game Matrix version,
or materialize Elo into Game Matrix V1. The authoritative CONTROL order is
`MODEL_FEATURE_COLUMNS` in
`src/nfl_quant/models/game_feature_matrix/definitions.py`.

## Historical cohort and temporal boundary

Requested seasons are exactly **2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025**.
Walk-forward OOF test seasons are **2019–2025**.

The inherited temporal standard is **current canonical game-order chronology**.
Elo V1 is game-order point-in-time safe: ratings use strictly earlier-kickoff
eligible results. It does not reconstruct historical source revisions or
result-availability timestamps. Result-availability-time safety is not claimed.
The experiment does not strengthen either source's temporal guarantees.

## Join and population integrity

Start from eligible labeled Game Matrix V1 games in the requested seasons:
final regular/postseason games with finite `target_home_margin`. Preserve the
baseline's frozen predictor and label validation. Every requested season must
contain labeled games; duplicate game IDs and naive kickoffs are errors.

For every eligible matrix game require exactly two matching Elo V1 rows, keyed by
`(game_id, team_id, feature_version)`, with
`feature_version=team_game_elo_context_v1`:

- HOME: `team_id == home_team_id`, `is_home == true`,
  `opponent_team_id == away_team_id`.
- AWAY: `team_id == away_team_id`, `is_home == false`,
  `opponent_team_id == home_team_id`.

Require reciprocal opponent IDs and agreement of target kickoff, season, phase,
and neutral-site metadata with canonical game/matrix context where applicable.
Aware timestamps normalize to UTC. Both Elo values must be finite, non-null
numeric ratings; boolean, string, NaN, or infinite values are integrity failures.

Missing expected Elo rows, duplicate matching Elo rows, unexpected versions in
the selected input, or metadata mismatches fail the experiment. Do not silently
inner-join away missing games. Extra mapping fields cannot enter feature arrays.

CONTROL and TREATMENT use exactly the same game IDs, order, target labels, and
shared predictor values. No source-coverage exclusion cohort is permitted:
validated Elo coverage is complete for the expected historical corpus.

## Cold-start policy

Cold starts are valid semantic observations and remain in the experiment.
Their `pregame_elo_rating=1500.0` is part of the frozen feature definition.

Do not convert cold starts to missing, exclude cold-start games, add a cold-start
indicator, or use `games_prior` or `season_games_prior` as predictors.

## Exact CONTROL and TREATMENT contracts

CONTROL contains exactly **120 raw predictors**: `MODEL_FEATURE_COLUMNS` in its
frozen declared order. No existing Matrix V1 column may be removed or reordered.

CONTROL excludes Elo Context, QB Context, Availability / Injuries, Rest Context,
Venue / Travel Context, combined pregame context, market features, and derived
experimental features.

TREATMENT contains exactly **122 raw predictors**. Its first 120 columns are the
identical CONTROL block, including missing-value positions. Append only:

1. `home_pregame_elo_rating`
2. `away_pregame_elo_rating`

Use the stored unadjusted pregame ratings. Do not manually add
HOME_FIELD_ADVANTAGE to the home predictor.

Do not include or derive home-minus-away Elo, any Elo differential, expected home
or away win probability, HFA-adjusted Elo, postgame Elo, Elo update/delta,
`games_prior`, `season_games_prior`, fingerprints, persistence clocks, team IDs,
opponent IDs, target kickoff, season, week, or any other Elo metadata/diagnostics.

## Frozen estimator and preprocessing

Each arm receives a fresh instance of the same pipeline inside every fold:

```python
SimpleImputer(
    strategy="median",
    add_indicator=True,
    keep_empty_features=True,
)
StandardScaler()
Ridge(alpha=10.0, solver="svd")
```

These are consecutive pipeline stages. All preprocessing is fit exclusively on
training-fold data. Legitimate missingness in the original 120 predictors retains
the baseline policy. Elo values are not missing. Learned missingness indicators
may change transformed width; raw widths remain exactly 120 and 122.

No estimator changes, treatment-specific preprocessing, hyperparameter tuning,
feature selection, post-result tuning, HGB comparison, or interaction model.

## Walk-forward validation and target

Use expanding-season walk-forward folds:

| Training seasons | Test season |
| --- | --- |
| 2018 | 2019 |
| 2018–2019 | 2020 |
| 2018–2020 | 2021 |
| 2018–2021 | 2022 |
| 2018–2022 | 2023 |
| 2018–2023 | 2024 |
| 2018–2024 | 2025 |

The latest training kickoff must be strictly earlier than the earliest test
kickoff. Both arms use identical train games, test games, and labels, producing
paired OOF predictions by game. No shuffled or random train/test split is allowed.

The only target is `target_home_margin = home_score - away_score`, read from
the matrix label. No alternate target, ATS target, or market spread participates.

## Primary metrics and improvement convention

Report pooled OOF CONTROL MAE, CONTROL RMSE, TREATMENT MAE, and TREATMENT RMSE.
Compute aggregate metrics from all concatenated OOF predictions, not an
unweighted mean of season metrics.

Positive improvement means TREATMENT is better:

```text
MAE improvement  = CONTROL MAE  - TREATMENT MAE
RMSE improvement = CONTROL RMSE - TREATMENT RMSE
```

Per-season metrics are descriptive only.

## Paired bootstrap

Freeze **20,000 resamples**, **seed 42**, **95% confidence**, using the paired
game-level percentile bootstrap convention of prior context ablations.

For each paired OOF game compute:

- CONTROL absolute error minus TREATMENT absolute error.
- CONTROL squared error minus TREATMENT squared error.

Each resample draws the OOF population size with replacement. Use the same sampled
game indices for both arms, and take the mean paired difference. The 95% interval
uses the 2.5th and 97.5th percentiles of the resampled means.

Report observed MAE improvement, bootstrap mean MAE improvement, and its 95% CI;
also report observed mean squared-error improvement, bootstrap mean squared-error
improvement, and its 95% CI. Do not bootstrap arms independently or reinterpret
the MSE interval as an RMSE interval.

## Frozen promotion gate and season diagnostics

TREATMENT is promotion-eligible only if **all four** aggregate OOF conditions hold:

1. MAE improvement > 0.
2. RMSE improvement > 0.
3. Paired MAE-improvement 95% CI lower bound > 0.
4. Paired MSE-improvement 95% CI lower bound > 0.

Failure of any condition means not promotion-eligible. Equality to zero does not
pass. Eligibility does not automatically replace the production model; any
production change requires separate review. The gate cannot change after results.

Report descriptively the number of the **7** test seasons with strictly lower
TREATMENT MAE and strictly lower TREATMENT RMSE. These counts are diagnostics,
not additional gates, and cannot rescue a failed aggregate gate.

## Deterministic experiment fingerprint

Use canonical deterministic semantic hashing over the exact joined population,
ordered by `(kickoff_at, game_id)`. Input row order must not change the hash.
For every ordered eligible game bind:

- game_id;
- Game Matrix semantic source_fingerprint;
- home Elo Context source_fingerprint;
- away Elo Context source_fingerprint;
- exact home_pregame_elo_rating;
- exact away_pregame_elo_rating;
- target_home_margin.

Also bind experiment version, Game Matrix version, Elo Context version, ordered
CONTROL and TREATMENT feature contracts, requested seasons, and target name.
Exclude created_at, updated_at, ingestion clocks, database URLs, and generated
prediction values. Neither fitting nor imputation changes this data fingerprint.

## Database access

The future live runner reads only `models.game_feature_matrix` and
`features.team_game_elo_context` from **one REPEATABLE READ, READ ONLY database
snapshot**. Perform no database writes. Do not use stored Elo as a training target
or mutate either source. No Elo replay/recalculation belongs in this experiment.

## Expected outputs

Output root:

```text
outputs/experiments/spread_home_margin_elo_context_ablation_v1/primary_canonical_chronology/
```

Expected files: `metrics.json`, `manifest.json`, and
`walk_forward_predictions.csv`. Generated outputs remain outside source control.
No fitted production model artifact is created.

Each OOF CSV row must permit exact paired reconstruction and include at least:

```text
game_id
season
kickoff_at
home_team_id
away_team_id
actual_home_margin
control_predicted_home_margin
treatment_predicted_home_margin
control_error
treatment_error
control_absolute_error
treatment_absolute_error
control_squared_error
treatment_squared_error
```

Signed errors are predicted minus actual home margin. Absolute and squared errors
derive from those errors. Do not include market spreads or ATS outcomes.

## Manifest

Record at least:

- experiment_version, cohort_name, temporal_standard;
- matrix_version, elo_context_version, baseline_model_version, target;
- CONTROL raw feature count and ordered columns;
- TREATMENT raw feature count and ordered columns, ordered Elo columns;
- Ridge alpha, solver, and exact preprocessing contract;
- requested seasons, OOF seasons, OOF game count, and population summary;
- cold-start policy;
- bootstrap resamples, bootstrap seed, and confidence level;
- experiment data fingerprint;
- Python version and relevant library versions;
- the frozen four-condition promotion policy and separate-review requirement.

## Upstream population expectations, not experiment results

The validated upstream feature/source corpus contains **2227 historical eligible
games for 2018–2025** and **4454 Elo team-game rows**. These are source-population
expectations only, not experiment performance results.

Standard walk-forward produces OOF predictions for 2019–2025. The existing
baseline historical OOF population is **1960 games**, but the future runner must
verify the actual joined population. This number must never substitute for
integrity checks or justify silently dropping or fabricating games.

## Interpretation boundaries and exclusions

This experiment tests whether two raw pregame Elo ratings add incremental linear
signal beyond Game Matrix V1 under the frozen Ridge architecture.

A positive result does not prove universal Elo superiority, optimal Elo parameters,
market edge, betting profitability, probability-calibration improvement, or that
Elo should automatically replace other strength measures.

A negative result does not prove that opponent-adjusted ratings are useless,
Elo-like models are generally ineffective, nonlinear use of Elo would fail, or a
different Elo representation would fail.

Elo differential, expected win probability, parameter changes, dynamic K, MOV
adjustment, interactions, HGB, nonlinear models, or market-relative evaluation
require separate preregistration.

Out of scope: Elo tuning or methodology changes; HGB; matchup interaction V2;
QB Context; Availability / Injuries; Rest Context; Venue / Travel Context;
combined context; weather; market lines; ATS; fair pricing; calibration; EV;
Kelly; totals; player props; parlays; production prediction persistence.

## Execution freeze

Before the first live experiment execution:

- Commit this preregistration before implementation.
- Review and freeze implementation before observing historical experiment metrics.
- Pass dataset/join tests and exact 120/122 feature-contract tests.
- Prove identical CONTROL/TREATMENT populations.
- Pass walk-forward, bootstrap, and promotion-gate tests.
- Pass read-only snapshot behavior tests.
- Pass targeted experiment tests and full repository tests.
- Pass Ruff, pip check, and git diff --check.

Only after preregistration and implementation freeze may historical experiment
metrics be observed. Later observed results must be recorded in a clearly
separated realized-results section or separate results/validation document,
without rewriting this frozen methodology.
