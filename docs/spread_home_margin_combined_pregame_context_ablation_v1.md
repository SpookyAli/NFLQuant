# Spread Home Margin Combined Pregame Context Ablation V1

## Status and identity

**PRE-REGISTRATION ONLY.** Experiment version:
`spread_home_margin_combined_pregame_context_ablation_v1`.

This document freezes the design before implementation and before any live
historical result for this experiment is observed. No predictive conclusion or
promotion decision exists. Dataset, evaluator, runner, and CLI implementation
belong to a separate milestone; this document does not create them.

The question is whether the already-frozen combined pregame contextual information
adds incremental predictive signal for NFL home scoring margin beyond the original
frozen Game Matrix V1 predictors. This is a controlled information ablation, not a
new Game Matrix version, model-tuning experiment, nonlinear interaction experiment,
production promotion, market experiment, or weather experiment.

## Authorities and frozen sources

The design follows the existing Availability, Rest, and Venue & Travel ablation
pre-registrations and the Team Game Pregame Context V1 contract:

- `docs/spread_home_margin_availability_ablation_v1.md`
- `docs/spread_home_margin_rest_context_ablation_v1.md`
- `docs/spread_home_margin_venue_travel_context_ablation_v1.md`
- `docs/team_game_pregame_context_v1.md`

Authoritative predictor definitions are located at:

- `src/nfl_quant/models/game_feature_matrix/definitions.py`,
  `MODEL_FEATURE_COLUMNS` (the repository location is `models/`, not `features/`).
- `src/nfl_quant/features/team_game_pregame_context/definitions.py`,
  `TEAM_CONTEXT_PREDICTORS`.
- `src/nfl_quant/features/venue_travel_context/definitions.py`,
  `GAME_VENUE_PREDICTORS`.

Estimator and evaluation conventions come from
`src/nfl_quant/models/spread_home_margin/model.py`, `definitions.py`,
`dataset.py`, and `evaluation.py`. Paired bootstrap conventions come from
`src/nfl_quant/models/spread_home_margin_qb_ablation/evaluation.py` and
`definitions.py`; existing Availability runner conventions govern snapshot
lifetime and reproducibility reporting. No source contract is changed here.

| Source | Frozen version | Join grain |
| --- | --- | --- |
| `models.game_feature_matrix` | `game_matrix_v1` | Game |
| `features.team_game_pregame_context` | `team_game_pregame_context_v1` | Team-game, home and away |
| `features.game_venue_context` | `game_venue_context_v1` | Game |

The integrated source already carries the frozen lineage for QB
`qb_starter_context_v1`, Availability `team_game_availability_v1`, Rest
`team_game_rest_context_v1`, and Team Travel `team_game_travel_context_v1`.
Do not join those four component team-context tables independently for this
experiment. Game Venue remains separately joined at game grain.

## CONTROL and TREATMENT contracts

CONTROL contains exactly the existing ordered **120** `MODEL_FEATURE_COLUMNS`.
TREATMENT contains exactly **168** raw predictors: those same 120 columns followed
by **48** ordered context columns. Its first 120 columns must be byte-for-byte /
value-for-value identical to CONTROL, including missing-value positions and row
order. Both arrays must use the same representation for the shared block.

The additional columns must be generated and validated from frozen contracts:

```python
ADDED_COLUMNS = (
    *GAME_VENUE_PREDICTORS,
    *(f"home_{field}" for field in TEAM_CONTEXT_PREDICTORS),
    *(f"away_{field}" for field in TEAM_CONTEXT_PREDICTORS),
)
TREATMENT_COLUMNS = (*MODEL_FEATURE_COLUMNS, *ADDED_COLUMNS)
```

This is a declarative documentation specification, not an implemented module.
Future contract tests must assert exact names/order, counts 120/48/168, uniqueness,
and exact equality of the shared 120-column block. Source semantics must not be
independently redefined. The frozen additional order is:

1. `venue_elevation_m`
2. `international_venue_flag`
3. `home_qb1_changed_from_previous_game`
4. `home_qb1_prior_team_games`
5. `home_qb1_prior_season_games`
6. `home_qb1_consecutive_team_games`
7. `home_team_qb1_changes_season_prior`
8. `home_qb1_season_share_prior`
9. `home_listed_player_count`
10. `home_report_status_known_count`
11. `home_report_out_count`
12. `home_report_doubtful_count`
13. `home_report_questionable_count`
14. `home_practice_status_known_count`
15. `home_practice_dnp_count`
16. `home_practice_limited_count`
17. `home_practice_full_count`
18. `home_rest_hours_since_previous_kickoff`
19. `home_short_rest_flag`
20. `home_extended_rest_flag`
21. `home_games_in_prior_14_days`
22. `home_games_in_prior_21_days`
23. `home_distance_from_home_anchor_km`
24. `home_timezone_shift_from_home_anchor_hours`
25. `home_absolute_timezone_shift_from_home_anchor_hours`
26. `away_qb1_changed_from_previous_game`
27. `away_qb1_prior_team_games`
28. `away_qb1_prior_season_games`
29. `away_qb1_consecutive_team_games`
30. `away_team_qb1_changes_season_prior`
31. `away_qb1_season_share_prior`
32. `away_listed_player_count`
33. `away_report_status_known_count`
34. `away_report_out_count`
35. `away_report_doubtful_count`
36. `away_report_questionable_count`
37. `away_practice_status_known_count`
38. `away_practice_dnp_count`
39. `away_practice_limited_count`
40. `away_practice_full_count`
41. `away_rest_hours_since_previous_kickoff`
42. `away_short_rest_flag`
43. `away_extended_rest_flag`
44. `away_games_in_prior_14_days`
45. `away_games_in_prior_21_days`
46. `away_distance_from_home_anchor_km`
47. `away_timezone_shift_from_home_anchor_hours`
48. `away_absolute_timezone_shift_from_home_anchor_hours`

Game-level predictors come first, then all 23 home predictors, then all 23 away
predictors. Game Venue predictors are not added to the team-grain source contract.

Excluded from predictor arrays: `game_id`, `team_id`, `opponent_team_id`, `season`,
kickoff timestamps, feature-version columns, `qb1_player_id`,
`qb1_resolution_status`, `qb1_candidate_count`, `availability_coverage_status`,
`availability_source_time_basis`, `anchor_venue_id`, `target_venue_id`, all
fingerprints, venue IDs/names, country fields, market fields, weather, roof, and
surface. These exclusions apply to both home/away copies where applicable.
Metadata can support joins, audits, and manifests only.

No manually created differentials, interactions, scores, rates, encodings, or
derived missingness flags outside the frozen pipeline are allowed. Existing
rates/shares already in the frozen 120/48 columns remain unchanged; this prohibition
concerns new derived predictors, not removal of frozen columns.

## Population, NULL policy, and integrity

Start with the existing Matrix V1 labeled-final selection in the requested seasons:
`game_status=final` and non-NULL `target_home_margin`. Preserve its logical predictor
aliases, original predictor missingness handling, and finite numeric target checks.
Target is exactly `target_home_margin = home score - away score`; no alternate
target is permitted.

Cohort eligibility is resolved **before fitting either arm**, for training and
test seasons alike. CONTROL and TREATMENT always have identical eligible game IDs,
order, and target values. Do not fit a broader CONTROL population.

QB `missing` and `ambiguous` are valid semantic observations. Unresolved identity
does not exclude a game; nullable QB predictors remain NULL. Rest cold starts also
remain eligible, with NULL hours/flags and the upstream counts unchanged. Do not
manually replace NULL with zero. Only the frozen training-fold imputer may handle
these missing values, including its existing missingness indicators.

All three Travel values on each side must be non-NULL and finite, distance must be
nonnegative, and absolute timezone shift must equal the absolute signed shift.
Game Venue elevation must be finite and non-NULL, and its international flag must
satisfy the existing boolean contract. Their missingness or invalidity is an
integrity failure, never a cohort exclusion or an invitation to impute.

Availability uses a complete-case eligibility rule so missing-source blocks cannot
become learned source-coverage indicators through `add_indicator=True`. Both sides
must have all nine finite, non-NULL, nonnegative counts and the required coverage
and source-time basis below. Invalid present values fail integrity checks.
Only the explicit legitimate Availability missing states exclude games.

Before applying exclusions, every labeled Matrix target must resolve exactly one
Game Venue V1 row and exactly one home and one away integrated V1 row. A missing
integrated row is not equivalent to an existing row with Availability
`missing_source`. Validate all required joins and non-Availability integrity even
when a game's Availability state will exclude it.

Fail loudly on missing expected rows, duplicates, wrong versions, wrong games,
teams, opponents, home/away orientation, seasons, aware kickoffs, home/away inversion,
venue mismatch, lineage mismatch, or nonfinite required values. Do not silently
drop an integrity failure. Source loads must filter the exact frozen versions;
missing expected version rows must fail rather than fall back to another version.

Both integrated `target_venue_id` values must equal the joined Game Venue `venue_id`.
The integrated rows retain `game_venue_source_fingerprint`; each must equal the
joined Game Venue `source_fingerprint`, not its `venue_source_fingerprint`. This
checks the stored Travel/Game Venue lineage without independent component joins.
Integrated upstream version provenance must match the frozen versions above.

## PRIMARY cohort: primary_strict

Requested seasons: **2018-2024**. OOF test seasons: **2019-2024**.
Cohort name: `primary_strict`.

Both integrated team rows must have:

- `availability_coverage_status=present`;
- `availability_source_time_basis=source_modified`;
- all nine Availability predictors finite and non-NULL.

`missing_source` and `no_eligible_pregame_rows` exclude the entire game from both
arms. Preserve their upstream NULL blocks for audit; do not impute them. The
`missing_source` state must use its corresponding `missing_source` time basis;
`no_eligible_pregame_rows` must retain the cohort-appropriate source clock.
Unknown coverage states, inconsistent coverage/basis pairs, and temporally
forbidden bases fail the run. Historical `observed_at` and `week_aligned_backfill`
are forbidden for 2018-2024 in both cohorts.

Record every exclusion by season, game, team/side, coverage status, time basis,
and reason. Record both sides if both fail eligibility. Count excluded games by
distinct game ID; overlapping reason totals must not be summed as unique games.
Report source coverage/time-basis distributions before eligibility filtering and
eligible counts separately. An empty eligible requested season fails evaluation;
no pre-registered fold may be silently skipped.

The Availability temporal standard is **source-modification-time filtering over
retained source records**. This does not claim a complete historical revision
archive or exact first publication time. `primary_strict` names the Availability
source-clock rule, not a blanket strict-PIT guarantee for all combined sources.
Only PRIMARY may support promotion consideration.

## SENSITIVITY cohort: sensitivity_2025_backfill

Requested seasons: **2018-2025**. OOF test seasons: **2019-2025**.
Cohort name: `sensitivity_2025_backfill`.
Temporal label: `non_strict_week_aligned_sensitivity`.

2018-2024 eligibility remains exactly the PRIMARY rule. For 2025, both integrated
team rows must have `availability_coverage_status=present`,
`availability_source_time_basis=week_aligned_backfill`, and all nine Availability
predictors complete and finite. Explicit legitimate missing states exclude games
from both arms as above; unknown states, invalid values, and forbidden time bases
fail. A 2025 present row labeled `source_modified` or `observed_at` is not accepted
into this historical-backfill sensitivity.

2025 historical rows are **NON-STRICT PIT**. The sensitivity is reported separately;
it cannot promote treatment, rescue a failed PRIMARY, or change PRIMARY's promotion
decision. Never combine PRIMARY and SENSITIVITY metrics into a single conclusion.

## Frozen estimator and walk-forward evaluation

Each arm receives its own fresh instance for every fold of exactly:

```python
SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
StandardScaler()
Ridge(alpha=10.0, solver="svd")
```

All preprocessing is fit on training rows only. No alpha tuning, estimator change,
feature selection, interaction search, treatment-specific preprocessing, global
preprocessing, or post-result tuning is allowed. Raw counts stay 120 and 168;
transformed counts can vary by fold due to the frozen imputer's indicators and
must be reported. Availability complete cases must not create coverage indicators.

PRIMARY uses six expanding-season folds:

| Training seasons | Test season |
| --- | --- |
| 2018 | 2019 |
| 2018-2019 | 2020 |
| 2018-2020 | 2021 |
| 2018-2021 | 2022 |
| 2018-2022 | 2023 |
| 2018-2023 | 2024 |

SENSITIVITY uses those six folds and adds `2018-2024 -> 2025`, for seven folds.
Each fold requires `max(train kickoff_at) < min(test kickoff_at)`. No shuffle or
random split is permitted. Every eligible test game must receive exactly one
paired prediction from each arm. Duplicate OOF game IDs, missing predictions,
extra predictions, nonfinite predictions, and arm population mismatches fail.

## Metrics and paired bootstrap

Report pooled individual OOF CONTROL MAE/RMSE and TREATMENT MAE/RMSE, not averages
of season metrics. Improvement is **positive = CONTROL error - TREATMENT error**;
aggregate MAE/RMSE improvements are the corresponding control metric minus
treatment metric. Signed prediction error follows the existing convention,
prediction minus actual. Per-season metrics and direction are descriptive only,
never a promotion criterion.

Freeze **20,000 resamples**, **seed 42**, **95% percentile intervals**, and paired
game-level resampling. For each game compute control absolute error minus
treatment absolute error, and control squared error minus treatment squared error.
Use the identical sampled game indices for both arms and both difference series.
Follow the existing NumPy `default_rng(42)` convention, averaging each resampled
paired-difference series and taking the 2.5th/97.5th percentiles.

Report observed MAE improvement, bootstrap mean MAE improvement, MAE improvement
95% CI, observed RMSE improvement, bootstrap mean MSE improvement, and MSE
improvement 95% CI. Explicitly distinguish the observed mean paired difference
from the mean across bootstrap resample means; report both with unambiguous names.
The existing helper's `mean_improvement` is the observed paired-difference mean,
so it must not be mislabeled as a bootstrap-replicate mean.

**The MSE interval is not an RMSE interval.** No independent-arm bootstrap or
post-hoc clustered bootstrap replacement is allowed. This game-level procedure
does not claim season-clustered uncertainty adjustment.

## Pre-registered promotion gate

PRIMARY treatment is promotion-eligible only if all four hold:

1. Aggregate MAE improvement > 0.
2. Aggregate RMSE improvement > 0.
3. Paired MAE-improvement 95% CI lower bound > 0.
4. Paired MSE-improvement 95% CI lower bound > 0.

Failure of any condition means **NOT promotion-eligible**. Passing all four means
only eligibility for a later promotion/design milestone. It does not automatically
change Game Matrix, replace the production model, create a new champion, or change
the frozen `spread_home_margin_ridge_v1` baseline. SENSITIVITY cannot affect this
gate. The gate must not change after live results are observed.

## Snapshot and deterministic experiment-data fingerprint

The future runner must load Matrix V1, integrated context V1, and Game Venue V1
from one READ ONLY / REPEATABLE READ snapshot. If both cohorts are requested,
load the union of seasons once and derive the two populations separately. There
are no database writes. Close the snapshot before fitting, following existing
experiment runner patterns.

Compute a separate deterministic SHA-256 experiment-data fingerprint for each
exact joined eligible population, including eligible training-only 2018 rows.
Canonicalize aware kickoff timestamps to UTC and sort by kickoff/game_id so input
ordering cannot affect the hash. Use deterministic semantic serialization; retain
legitimate NULLs as missing semantic values, not imputed values or persistence
clocks. Include at least, per ordered game:

- `game_id`;
- Matrix V1 semantic `source_fingerprint`;
- Game Venue Context `source_fingerprint`;
- home and away integrated Team Game Pregame Context `source_fingerprint`;
- all exact 48 context predictor values in their frozen order;
- `target_home_margin`.

The global fingerprint payload must identify experiment version, matrix version,
integrated context version, Game Venue version, cohort, and temporal standard.
For PRIMARY, record its source-modification-time standard with the combined-source
limitations; for SENSITIVITY, record `non_strict_week_aligned_sensitivity` and those
limitations. Exclude `created_at`, `updated_at`, incidental storage IDs, and other
persistence clocks. Canonical game ID is semantic identity, not an incidental ID.
No imputation, fitting, or predictor derivation occurs during fingerprinting.

## Future artifacts and manifest

Default gitignored output root:
`outputs/experiments/spread_home_margin_combined_pregame_context_ablation_v1/`.

Each of `primary_strict/` and `sensitivity_2025_backfill/` will contain:

- `metrics.json`;
- `manifest.json`;
- `walk_forward_predictions.csv`;
- `exclusions.csv`.

Prediction records identify game, season, kickoff, teams, actual home margin,
both predictions, signed/absolute/squared errors, and paired improvements.
Generated outputs remain gitignored. No production model artifact or final
production refit is created. This task creates none of these outputs.

Each manifest must include:

- Experiment version, cohort, temporal label and limitations; Matrix, integrated
  context, and Game Venue versions.
- Exact ordered CONTROL columns, exact ordered 48 added columns, exact ordered
  TREATMENT columns, raw counts 120/168, and transformed counts by fold.
- Estimator and preprocessing settings, with training-fold-only fitting scope.
- Requested seasons, test seasons, eligible/excluded populations, and exclusion
  reasons, with explicit denominators and deduplicated game counts.
- QB resolution, Availability coverage, and Availability source-time-basis
  distributions; relevant context predictor NULL counts, distinguishing candidate
  and eligible populations so source exclusions remain auditable.
- Bootstrap settings, experiment-data fingerprint, Python version, and installed
  numpy/scikit-learn/scipy/joblib versions as used by existing experiments.
- The exact frozen promotion policy, including PRIMARY-only eligibility,
  sensitivity non-promotion, and no automatic promotion.

## Interpretation boundaries and out of scope

This experiment tests the incremental value of this exact frozen combined
representation under this exact frozen Ridge architecture. A negative result does
not establish that quarterbacks, injuries, rest, travel, or venue do not matter,
or that contextual information is generally non-predictive. It may mean this
representation and/or estimator does not extract useful incremental signal beyond
Matrix V1. A positive result does not establish causality. No individual component
attribution can be inferred from the combined treatment; component-specific
ablations exist separately.

Inherited temporal limitations remain: QB through 2024 is weekly historical
reconstruction without exact historical source-revision availability; modern QB
uses the latest snapshot strictly before kickoff across retained partitions, with
partition as provenance rather than a target-calendar-year filter. Rest uses
current canonical `core.game` chronology without historical schedule-revision
reconstruction. Venue/Travel uses current canonical resolution and frozen venue
corrections without historical source-revision reconstruction. Availability uses
the cohort-specific standards above. Combining sources does not strengthen their
PIT guarantees or invent an `available_at` clock.

Explicitly out of scope: Weather Context, market lines, spread pricing, EV, Kelly,
Totals, Player Props, parlays, model tuning, nonlinear models, context interactions,
feature differentials, new injury representations, confirmed starters, production
promotion, and Matrix V3 creation. Game Matrix V1/V2 and all frozen feature
contracts remain unchanged.

## Execution freeze

Before the first live experiment:

- This pre-registration must be committed and pushed.
- Implementation must be completed and its evaluation contract frozen in a
  separate milestone/branch.
- Exact feature-contract, primary/sensitivity eligibility, dataset integrity,
  temporal-fold, bootstrap, promotion-gate, fingerprint, and runner/CLI tests
  must pass.
- Ruff, the full repository test suite, `pip check`, and `git diff --check` must pass.

The first live historical result may be observed only after implementation and
evaluation contracts are frozen. Results must later be appended in a separate
section without rewriting this pre-registration. No realized-results section is
created now. Committing or pushing this document is not part of this task.

## Realized Results

These supplied, already-observed artifact results were observed only after the
pre-registration and implementation were frozen. The implementation freeze was
`9ca3256f535b84263eb57b9070e68689263182d6`, tagged
`spread-home-margin-combined-pregame-context-ablation-v1-freeze`.
The live run used `--cohort all`. PRIMARY and SENSITIVITY were loaded from one
READ ONLY / REPEATABLE READ 2018-2025 snapshot, as pre-registered. No source code
was modified between the implementation freeze and observing these results.
Generated artifact files are not committed as part of this documentation closeout.
The values below are recorded as supplied; the experiment was not rerun and metrics
were not recomputed for this closeout.

### Realized source and feature contract

| Contract | Value |
| --- | --- |
| Matrix | `game_matrix_v1` |
| Integrated context | `team_game_pregame_context_v1` |
| Game Venue | `game_venue_context_v1` |
| CONTROL raw predictors | 120 |
| Added context predictors | 48 |
| TREATMENT raw predictors | 168 |
| CONTROL transformed features, every fold | 228 |
| TREATMENT transformed features, every fold | 292 |

The transformed counts arise from the frozen preprocessing pipeline and its
missing indicators. No post-hoc feature engineering occurred.

### PRIMARY population and folds

Cohort: `primary_strict`. Requested seasons: 2018-2024. OOF seasons: 2019-2024.
The temporal standard remains source-modification-time filtering over retained
source records, subject to the pre-registered combined-source limitations.

| Season | Matrix games | Eligible games | Excluded games |
| --- | ---: | ---: | ---: |
| 2018 | 267 | 266 | 1 |
| 2019 | 267 | 267 | 0 |
| 2020 | 269 | 267 | 2 |
| 2021 | 285 | 285 | 0 |
| 2022 | 284 | 281 | 3 |
| 2023 | 285 | 277 | 8 |
| 2024 | 285 | 284 | 1 |

Unique excluded games: **15**. Exclusion side records: **22**.
Eligible population including training-only 2018: **1927**. OOF games: **1661**.

| Season | Exclusion reason | Unique games |
| --- | --- | ---: |
| 2018 | `missing_source` | 1 |
| 2020 | `missing_source` | 1 |
| 2020 | `no_eligible_pregame_rows` | 1 |
| 2022 | `missing_source` | 3 |
| 2023 | `missing_source` | 8 |
| 2024 | `missing_source` | 1 |

Experiment fingerprint:
`8597b588216d6d1d2ac2929525dc52222dc25b849ed2928cacd6acda7b4c5ede`.

Feature counts in the following table are CONTROL / TREATMENT.

| Training seasons | Test season | n_train | n_test | Raw | Transformed |
| --- | --- | ---: | ---: | --- | --- |
| 2018 | 2019 | 266 | 267 | 120 / 168 | 228 / 292 |
| 2018-2019 | 2020 | 533 | 267 | 120 / 168 | 228 / 292 |
| 2018-2020 | 2021 | 800 | 285 | 120 / 168 | 228 / 292 |
| 2018-2021 | 2022 | 1085 | 281 | 120 / 168 | 228 / 292 |
| 2018-2022 | 2023 | 1366 | 277 | 120 / 168 | 228 / 292 |
| 2018-2023 | 2024 | 1643 | 284 | 120 / 168 | 228 / 292 |

### PRIMARY aggregate OOF results

| Metric | CONTROL | TREATMENT |
| --- | ---: | ---: |
| MAE | 11.204929220549575 | 11.849038730622365 |
| RMSE | 14.341760258870568 | 15.293795432889597 |
| Mean actual margin | 1.5996387718242022 | 1.5996387718242022 |
| Mean predicted margin | 1.1519828583797944 | 0.8220152272507714 |
| Mean error | -0.44765591344440814 | -0.7776235445734307 |

The improvement convention remains **positive = CONTROL error - TREATMENT error**.
Observed aggregate MAE improvement: **-0.6441095100727896**.
Observed aggregate RMSE improvement: **-0.9520351740190289**.
**TREATMENT performed worse on both aggregate OOF metrics.**

### PRIMARY paired bootstrap and season direction

Configuration: **20,000 resamples**, **seed 42**, **95%** confidence,
**paired game-level percentile**.

| Improvement quantity | Observed mean | Bootstrap replicate mean | 95% CI |
| --- | ---: | ---: | --- |
| MAE | -0.644109510072788 | -0.6454895752547096 | [-0.8724431296929132, -0.4197246494745805] |
| Mean squared error | -28.214091420155533 | -28.262190839332373 | [-36.93883110159098, -19.797842541432402] |

Both confidence intervals are entirely below zero. The second interval is **MSE
improvement, not RMSE improvement**. Observed paired-difference means and bootstrap
replicate means are reported separately.

Across **6** test seasons, TREATMENT had better MAE in **1 of 6** and better RMSE in
**1 of 6**. Season direction is descriptive and did not participate in promotion.

### PRIMARY promotion gate outcome

| Frozen condition | Observed value | Outcome |
| --- | ---: | --- |
| Aggregate MAE improvement > 0 | -0.6441095100727896 | FAILED |
| Aggregate RMSE improvement > 0 | -0.9520351740190289 | FAILED |
| MAE improvement 95% CI lower bound > 0 | -0.8724431296929132 | FAILED |
| MSE improvement 95% CI lower bound > 0 | -36.93883110159098 | FAILED |

All four frozen conditions failed. **Promotion eligible: false.**
The runner field `promotion_authorized=true` means PRIMARY is the cohort authorized
to be evaluated by the promotion gate; it does **not** mean promotion occurred.
Because `eligible=false`, the treatment is **NOT promotion-eligible**.
**No model is promoted.**

### SENSITIVITY population and folds

Cohort: `sensitivity_2025_backfill`. Requested seasons: 2018-2025.
OOF seasons: 2019-2025. Temporal label: `non_strict_week_aligned_sensitivity`.
2025 historical rows are **NON-STRICT PIT**, use `week_aligned_backfill`, and remain
non-promotional. The 2018-2024 eligibility rules remain identical to PRIMARY.

| Season | Matrix games | Eligible games | Excluded games |
| --- | ---: | ---: | ---: |
| 2018 | 267 | 266 | 1 |
| 2019 | 267 | 267 | 0 |
| 2020 | 269 | 267 | 2 |
| 2021 | 285 | 285 | 0 |
| 2022 | 284 | 281 | 3 |
| 2023 | 285 | 277 | 8 |
| 2024 | 285 | 284 | 1 |
| 2025 | 285 | 285 | 0 |

Unique excluded games: **15**. Exclusion side records: **22**.
Eligible population including training-only 2018: **2212**. OOF games: **1946**.

Experiment fingerprint:
`3558d75b1bd540468f35543a2dc5f203e17b0a941f5655a5ebb32af2a47ba549`.

The first six folds are identical to PRIMARY. The additional fold is:

| Training seasons | Test season | n_train | n_test | Raw CONTROL / TREATMENT | Transformed CONTROL / TREATMENT |
| --- | --- | ---: | ---: | --- | --- |
| 2018-2024 | 2025 | 1927 | 285 | 120 / 168 | 228 / 292 |

### SENSITIVITY aggregate OOF results

| Metric | CONTROL | TREATMENT |
| --- | ---: | ---: |
| MAE | 11.072032511012951 | 11.603683395028675 |
| RMSE | 14.176572536133241 | 14.980150757623603 |
| Mean actual margin | 1.6623843782117163 | 1.6623843782117163 |
| Mean predicted margin | 1.3726453124174474 | 1.113814918889032 |
| Mean error | -0.2897390657942691 | -0.5485694593226845 |

Observed aggregate MAE improvement: **-0.5316508840157237**.
Observed aggregate RMSE improvement: **-0.803578221490362**.
**TREATMENT again performed worse on both aggregate metrics.**

### SENSITIVITY paired bootstrap and season direction

The same frozen configuration applies: 20,000 resamples, seed 42, 95% confidence,
paired game-level percentile.

| Improvement quantity | Observed mean | Bootstrap replicate mean | 95% CI |
| --- | ---: | ---: | --- |
| MAE | -0.5316508840157205 | -0.5313397037385705 | [-0.7267396448000196, -0.33829741944240965] |
| Mean squared error | -23.429707848883726 | -23.43365762410964 | [-30.811366719864548, -16.266621384284772] |

Again both intervals are entirely below zero; the squared-error interval is an
MSE improvement interval, not an RMSE improvement interval.
Across **7** test seasons, TREATMENT had better MAE in **2 of 7** and better RMSE in
**2 of 7**. These season-direction counts are descriptive only.

### SENSITIVITY promotion boundary

`promotion_authorized=false`; `eligible=false`.
Interpretation: **Non-promotional cohort; sensitivity only.**
Sensitivity cannot promote, rescue PRIMARY, override PRIMARY, or alter the PRIMARY
gate conclusion. Even if its metrics had been positive, it would remain
non-promotional under the pre-registration.

### Final experiment conclusion

Under the frozen Ridge architecture, adding the exact 48-predictor combined
pregame context representation to Game Matrix V1 materially worsened historical
OOF home-margin prediction on the PRIMARY cohort. This is stronger than merely
failing to find a benefit: aggregate MAE worsened, aggregate RMSE worsened, and
both the paired MAE-improvement CI and paired MSE-improvement CI were entirely
below zero.

The exact frozen combined representation did not add useful incremental linear
signal beyond Game Matrix V1 under Ridge(alpha=10) and, in this experiment,
degraded predictive performance. This does not establish that quarterbacks,
injuries, rest, travel, or venue do not matter, or that contextual information is
generally useless.

Multicollinearity, redundant information, nonlinear effects, representation
limitations, and interaction structure are hypotheses for future experiments only;
none was established by this experiment. Individual component attribution cannot
be inferred from the combined experiment. Previous component ablations remain the
proper evidence for their own frozen representations.

There are no Game Matrix version changes, no production model changes, and no
production model is promoted.
