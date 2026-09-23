# Game Model Matrix V2 + QB Context Ablation

This milestone tests whether published depth-chart QB1 continuity adds information
to the frozen PBP-based Ridge model. Depth-chart QB1 is not a confirmed actual
starter. Matrix V1, the Ridge champion, rejected matchup V2, and the HGB experiment
remain unchanged. No automatic promotion or final production model is produced.

## Matrix isolation and exact predictor contract

The V1 package continues to expose `GAME_MODEL_MATRIX_VERSION = "game_matrix_v1"`
and its original ordered 120 `MODEL_FEATURE_COLUMNS`. The parallel
`game_feature_matrix_v2` package exposes:

- `GAME_MODEL_MATRIX_V2_VERSION = "game_matrix_v2"`.
- `QB_CONTEXT_FEATURE_COLUMNS`: the exact ordered twelve columns below.
- `MODEL_FEATURE_COLUMNS_V2 = (*MODEL_FEATURE_COLUMNS, *QB_CONTEXT_FEATURE_COLUMNS)`:
  exactly 132 predictors, with the original 120 first, unchanged in order.
- `MODEL_TARGET_COLUMNS`: the imported V1 tuple
  `("target_home_margin", "target_total_points")`, separate from predictors.

```text
home_qb1_changed_from_previous_game
home_qb1_prior_team_games
home_qb1_prior_season_games
home_qb1_consecutive_team_games
home_team_qb1_changes_season_prior
home_qb1_season_share_prior
away_qb1_changed_from_previous_game
away_qb1_prior_team_games
away_qb1_prior_season_games
away_qb1_consecutive_team_games
away_team_qb1_changes_season_prior
away_qb1_season_share_prior
```

These are the six upstream ordered QB predictors, home then away. Their values
are copied exactly from published `qb_starter_context_v1` rows; no continuity is
re-derived. Player IDs, resolution status/count, source era/partition, and source
slice/history counts are never predictors. Missing or ambiguous QB1 identity does
not exclude a game. Legitimate nullable predictors remain NULL. Upstream
`team_qb1_changes_season_prior` must still be a non-null nonnegative integer for
each V2 side, even though the shared-table column permits NULL for V1 rows.

## Additive migration and publication

Migration `0013_add_qb_context_to_game_matrix.py` has revision `c9e3f5a701b2`, parent
`b8d2e4f690a1`. It alters the existing `models.game_feature_matrix`, adding twelve
nullable QB predictor columns and four nullable provenance columns. It creates no
new matrix table and performs no data updates. The existing unique key
`(game_id, matrix_version)` lets V1 and V2 coexist.

Change indicators are SMALLINT, counts INTEGER, shares DOUBLE PRECISION. Checks
allow NULL and otherwise enforce binary changes, nonnegative counts, and shares
in [0, 1]. V1 rows retain NULL in all sixteen additions. Downgrade drops only those
new checks/columns, preserving the original table and its original columns.

Every V2 target requires one canonical game, exactly two published pregame PBP
rows of the frozen version used by V1, and exactly two `qb_starter_context_v1`
rows. Each source is checked against game ID, team, opponent, home/away orientation,
kickoff, and version. Missing source rows are errors; unresolved QB1 rows are valid
sources. Labels use the existing V1 final-game result arithmetic; scheduled games
remain unlabeled. PBP pivoting reuses the frozen V1 builder.

The dedicated publisher uses a repeatable-read transaction per requested season,
checks duplicate targets, and caps write batches below PostgreSQL's parameter
limit. V2 upserts reject non-V2 input and compare all mutable fields using
`IS DISTINCT FROM`. True no-ops preserve `updated_at`. V1's publisher and CLI are
unchanged. A failure rolls back that season, while earlier completed seasons remain.

## Provenance and fingerprints

Existing `home_source_fingerprint` and `away_source_fingerprint` remain PBP hashes.
V2 additionally stores:

```text
qb_context_feature_version VARCHAR(32)
home_qb_source_fingerprint VARCHAR(64)
away_qb_source_fingerprint VARCHAR(64)
qb_source_max_updated_at TIMESTAMPTZ
```

The QB maximum covers the two QB input update times; `source_max_updated_at`
covers all four PBP/QB source updates. These observation/update clocks can be later
than historical kickoff and are provenance, not assertions of historical availability.

The V2 SHA-256 fingerprint includes target semantic metadata, matrix version,
both feature versions, all 132 predictors, both targets, and four upstream source
fingerprints. Surrogate row IDs and incidental creation/update timestamps are
excluded, including both max-update provenance clocks. Kickoff is normalized to
UTC, and stored double values are normalized consistently before canonical hashing.
A provenance-only correction updates persisted provenance without falsely changing
the semantic fingerprint.

## Independent validation and V1/V2 parity

The validator does not invoke either matrix row builder. It reuses V1's independent
field/label checks through a V1 projection, then independently checks QB source
orientation, versions, values, constraints, fingerprints, and all-source timestamps.
It checks duplicate/missing/extra matrix rows, every predictor's presence and finite
non-null values, and recomputes the V2 fingerprint with the shared hash encoder.

Parity compares exact canonical metadata, neutral-site/postseason flags, all
original 120 predictors, `target_home_margin`, and `target_total_points`. QB-only
fields, matrix version, combined fingerprints, and update provenance may differ.
The dedicated matrix validator also requires V1/V2 counterpart populations to
match for requested seasons, so absent V1 coverage cannot appear as a parity pass.
Publish/validate the corresponding V1 population first if it is missing or stale.

Reports include rows by season, explicit parity violations, and per-feature QB
NULL counts by season. The optional before/after baseline checks every V2 row's
full persisted values and `updated_at`; the CLI reports a count of no-op changes
and exits nonzero if any differ. Without a baseline it explicitly reports that
no-op stability has not been checked. A failed validation does not save a baseline.

## Controlled ablation

Experiment version: `spread_home_margin_qb_context_ablation_v1`.

Both branches use the **same ordered eligible Matrix V2 rows**, same
`target_home_margin`, and same test game IDs. The control selects the original
120 predictors; treatment selects all 132. Both call the frozen V1 factory for
separate fresh pipelines:

```python
SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
StandardScaler()
Ridge(alpha=10.0, solver="svd")
```

No estimator, interaction, alpha, or preprocessing change occurs. Every fold fits
its own imputer, missing indicators, scaler, and Ridge. Actual post-imputation
widths are recorded per branch/fold; they may exceed 120 and 132.

The runner reads both matrix versions in one read-only repeatable-read snapshot,
closes the database connection, then performs computation. V1 is read solely as
a population/shared-value reference: its predictors do not supply the control
array. Eligible final labeled V2 rows must exactly match eligible V1 IDs and shared
values before fitting. Duplicate games, missing seasons, mismatched populations,
wrong QB provenance version, and infinite inputs fail loudly. Nullable QB fields
are imputed from training data only.

V1's programmatic expanding-season folds are reused. For 2018–2025:

```text
2018      -> 2019
2018–2019 -> 2020
2018–2020 -> 2021
2018–2021 -> 2022
2018–2022 -> 2023
2018–2023 -> 2024
2018–2024 -> 2025
```

Training kickoff ranges must strictly precede test ranges. Test rows are paired
before prediction; branch lengths and final OOF game membership are explicitly
checked. No random split or shuffle is used. Per-fold metrics include MAE, RMSE,
mean error (`prediction - actual`), mean actual/predicted margin, train/test counts,
and control-minus-treatment MAE/RMSE improvements. Aggregate metrics pool individual
OOF predictions; fold metrics are never averaged to obtain overall metrics.

The unchanged historical corpus is expected to yield 2,227 labeled matrix games
and 1,960 OOF games. These are operator expectations, not hardcoded assertions.
The reference-population checks enforce agreement with the current frozen V1 setup.

## Paired bootstrap and interpretation

Exactly **20,000** game-level resamples, NumPy generator seed **42**, with **95%
percentile intervals** at the 2.5th and 97.5th percentiles. Each resample draws N
indices with replacement from the N paired OOF games and averages:

```text
absolute-error improvement = abs(control_error) - abs(qb_error)
squared-error improvement  = control_error**2 - qb_error**2
```

The same indices apply to both models; sampling paired differences implements
this directly. The report's point estimate is the observed mean difference,
and its interval comes from resampled mean differences. The squared-error interval
is a **mean squared-error improvement** interval, not an RMSE interval. Positive
means treatment improved; tests cover both directions and never require improvement.
Computation batches resamples to bound memory while preserving the seeded stream.

Game-level resampling does not model dependence between games or seasons. The
output is evidence for human review of direction, magnitude, season stability,
and uncertainty. There is no significance-triggered promotion, final refit, model
artifact, or post-hoc tuning on these folds. Upstream QB PIT limitations remain:
legacy weekly reconstruction lacks exact revision availability, while newer
snapshots have pre-kickoff event times but may have later source corrections.

## Historical Experiment Result

The completed historical experiment `spread_home_margin_qb_context_ablation_v1`
evaluated **1,960 paired OOF games** across test seasons **2019–2025**.

| Branch | Raw predictors | MAE | RMSE |
| --- | --- | --- | --- |
| Control | 120 | 11.06074135802531 | 14.176556215118117 |
| QB treatment | 132 | 11.12855550438136 | 14.34719467230146 |

The improvement convention is control minus QB treatment: **positive means the
QB treatment improved**. Realized aggregate improvements were:

- MAE improvement: **-0.06781414635604932**.
- RMSE improvement: **-0.17063845718334392**.

The paired bootstrap used **20,000 resamples**, **seed = 42**, and 95% percentile
confidence intervals:

| Quantity | Mean improvement | 95% CI |
| --- | --- | --- |
| MAE | -0.06781414635604918 | [-0.19596302703672677, 0.06141687329889655] |
| Mean squared error | -4.867248844511342 | [-8.975224708688899, -0.8231785331983056] |

The treatment had better MAE in **2/7** test seasons and better RMSE in **1/7**
test seasons. Aggregate MAE and RMSE both worsened. The MAE improvement interval
includes zero; the mean squared-error improvement interval is entirely negative.

### Decision

**NOT PROMOTED.** The frozen champion remains `spread_home_margin_ridge_v1`.

This result rejects this specific QB-context representation under the frozen
Ridge architecture. It does not imply that QB information is generally
non-predictive.

- No hyperparameter tuning was performed.
- No post-hoc feature selection was performed.
- No automatic promotion occurred.
- Matrix V2 remains preserved for reproducibility.

## Manual commands and outputs

Implementation tests use synthetic data and offline migration compilation only.
With existing database configuration and the required upstream/V1 publications:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\Activate.ps1
$matrixSeasons = 2018..2025
New-Item -ItemType Directory -Force outputs/experiments/spread_home_margin_qb_context_ablation_v1 | Out-Null

# Offline review of only migration 0013.
python -m alembic upgrade b8d2e4f690a1:c9e3f5a701b2 --sql > outputs/experiments/spread_home_margin_qb_context_ablation_v1/migration.sql
Get-Content outputs/experiments/spread_home_margin_qb_context_ablation_v1/migration.sql

# After review, verify current revision and upgrade manually.
python -m alembic current
python -m alembic upgrade c9e3f5a701b2

python scripts/modeling/publish_game_model_matrix_v2.py --seasons $matrixSeasons --batch-size 500
python scripts/modeling/validate_game_model_matrix_v2.py --seasons $matrixSeasons --write-baseline outputs/experiments/spread_home_margin_qb_context_ablation_v1/matrix-before.json

# No-op verification with unchanged upstream sources.
python scripts/modeling/publish_game_model_matrix_v2.py --seasons $matrixSeasons --batch-size 500
python scripts/modeling/validate_game_model_matrix_v2.py --seasons $matrixSeasons --baseline outputs/experiments/spread_home_margin_qb_context_ablation_v1/matrix-before.json

# Historical experiment, run only after matrix validation succeeds.
python scripts/modeling/run_spread_home_margin_qb_ablation.py --seasons $matrixSeasons
```

The experiment defaults to 2018–2025. Only `--seasons` and `--output-dir` are exposed;
there are no model/bootstrap tuning flags. Its default directory is
`outputs/experiments/spread_home_margin_qb_context_ablation_v1/`, already gitignored.

- `metrics.json`: per-fold and pooled control/treatment metrics, improvements,
  transformed counts, and paired bootstrap estimates/intervals.
- `walk_forward_predictions.csv`: one paired OOF row, sorted kickoff/game ID,
  with the exact ordered columns below.
- `manifest.json`: experiment/matrix/QB versions, both ordered feature contracts,
  counts, alpha, requested seasons and OOF test seasons, fold definitions/counts,
  bootstrap settings, training fingerprint, Python and library versions.

```text
game_id,season,kickoff_at,home_team_id,away_team_id,actual_home_margin,
control_predicted_home_margin,control_error,control_absolute_error,control_squared_error,
qb_predicted_home_margin,qb_error,qb_absolute_error,qb_squared_error,
absolute_error_improvement,squared_error_improvement
```

Inspect migration SQL, publication row/change counts, parity/missingness reports,
the no-op baseline comparison, paired OOF membership, season metrics, pooled errors,
and bootstrap intervals. No production champion artifact is overwritten. Injuries,
weather, rest/travel, QB performance, market data, totals modeling, new estimators,
interactions, and automatic promotion remain outside this milestone.
