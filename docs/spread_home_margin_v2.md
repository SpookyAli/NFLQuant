# Spread Matchup Features V1 / Home Margin V2

This controlled feature ablation keeps frozen `spread_home_margin_ridge_v1`
unchanged. It imports the same `game_matrix_v1` logical 120-column contract,
`target_home_margin`, alpha 10.0, dataset preparation, fingerprinting, expanding
season folds, metrics, and V1 pipeline factory. Only the feature representation changes.
No historical performance result is embedded in the implementation.

## Experiment status

**Status: evaluated / not promoted**

Spread Matchup Features V1 was evaluated as a controlled feature-engineering
experiment against the frozen `spread_home_margin_ridge_v1` baseline.

Historical walk-forward evaluation over 2018-2025 produced 1,960 OOF
predictions.

Aggregate results:

| Model | MAE | RMSE |
| --- | ---: | ---: |
| Training-mean benchmark | 11.086999 | 14.280539 |
| V1 Ridge | 11.060741 | 14.176556 |
| V2 Matchup Ridge | 11.457075 | 14.881253 |

V2 change versus V1:

- MAE improvement: -0.396334
- RMSE improvement: -0.704696

Positive improvement values mean V2 is better. Both aggregate values are
negative, so the matchup-interaction model is not promoted.

The production/reference champion remains:

`spread_home_margin_ridge_v1`

The experiment is retained to document the tested hypothesis and prevent the
same interaction design from being reintroduced without new evidence.

The result does not imply that matchup effects are unimportant. It shows only
that this specific standardized interaction representation did not improve
out-of-fold home-margin prediction under the fixed Ridge V1 modeling contract.

## Conclusion

`spread_home_margin_ridge_matchup_v2` is an experimental artifact only and
must not replace `spread_home_margin_ridge_v1` for future inference workflows.

A future nonlinear-model experiment should begin again from the original
120-feature `game_matrix_v1` contract rather than stacking these 27 matchup
interactions by default.

## Representation and ordered contract

Simple home-away differences are linear combinations of existing predictors;
they do not expand the linear function space (although redundant columns can
change Ridge regularization). V2 instead appends explicit nonlinear products:

```text
interaction = z(home offense) * z(away defense)
            - z(away offense) * z(home defense)
```

Each z value uses training-fitted median imputation and standardization.
The nine pairs below are ordered within each upstream window: `l3`, `l5`, `season`.

| Metric | Offense suffix | Defense suffix |
| --- | --- | --- |
| epa_per_play | offense_epa_per_play | defense_epa_allowed_per_play |
| success_rate | offense_success_rate | defense_success_rate_allowed |
| explosive_rate | offense_explosive_rate | defense_explosive_rate_allowed |
| dropback_rate | offense_dropback_rate | defense_dropback_rate_faced |
| neutral_dropback_rate | neutral_dropback_rate | neutral_dropback_rate_faced |
| plays_per_drive | offense_plays_per_drive | defense_plays_per_drive_allowed |
| avg_game_clock_seconds_between_plays | offense_avg_game_clock_seconds_between_plays | defense_avg_game_clock_seconds_between_plays_allowed |
| plays_per_game | offense_plays_per_game | defense_plays_per_game |
| drives_per_game | offense_drives_per_game | defense_drives_faced_per_game |

`MATCHUP_FEATURE_VERSION = "spread_matchup_interactions_v1"` identifies this exact
ordered `MATCHUP_INTERACTION_COLUMNS` contract:

```text
matchup_interaction_l3_epa_per_play
matchup_interaction_l3_success_rate
matchup_interaction_l3_explosive_rate
matchup_interaction_l3_dropback_rate
matchup_interaction_l3_neutral_dropback_rate
matchup_interaction_l3_plays_per_drive
matchup_interaction_l3_avg_game_clock_seconds_between_plays
matchup_interaction_l3_plays_per_game
matchup_interaction_l3_drives_per_game
matchup_interaction_l5_epa_per_play
matchup_interaction_l5_success_rate
matchup_interaction_l5_explosive_rate
matchup_interaction_l5_dropback_rate
matchup_interaction_l5_neutral_dropback_rate
matchup_interaction_l5_plays_per_drive
matchup_interaction_l5_avg_game_clock_seconds_between_plays
matchup_interaction_l5_plays_per_game
matchup_interaction_l5_drives_per_game
matchup_interaction_season_epa_per_play
matchup_interaction_season_success_rate
matchup_interaction_season_explosive_rate
matchup_interaction_season_dropback_rate
matchup_interaction_season_neutral_dropback_rate
matchup_interaction_season_plays_per_drive
matchup_interaction_season_avg_game_clock_seconds_between_plays
matchup_interaction_season_plays_per_game
matchup_interaction_season_drives_per_game
```

## Pipeline

```python
Pipeline([
    ("imputer", SimpleImputer(strategy="median", add_indicator=True,
                              keep_empty_features=True)),
    ("scaler", StandardScaler()),
    ("matchup", MatchupInteractionTransformer()),
    ("ridge", Ridge(alpha=10.0, solver="svd")),
])
```

The transformer indexes only the first 120 standardized base columns. It preserves
these and all scaled missing indicators, then appends exactly 27 interactions.
Thus the fitted width is `147 + training-learned missing indicator count`.
Its fit records dimensions and the interaction contract; it learns no statistics.
There is no full polynomial expansion, tuning, or feature selection.

## Evaluation and point-in-time boundaries

The matrix-only V1 loader selects current-version final games with a non-null target.
The runner reads a repeatable-read, read-only snapshot, closes the connection, then
performs local computation. No migrations, prediction tables, or database writes occur.

Each expanding-season fold fits two fresh, independent pipelines on identical
training arrays: V2 and the existing frozen V1 factory. Both predict the same test
arrays. The constant benchmark is that fold's training target mean. No fitted V1
artifact or historical reference numbers are reused. For 2018–2025 the seven
programmatic folds end with 2018 through 2024 predicting 2025.

Training kickoff ranges must precede test kickoff ranges. Imputation, missing
indicators, and scaling are fitted only on training rows. Test labels are used only
for evaluation. Matrix pregame temporal guarantees are inherited from the upstream
rolling feature pipeline; this milestone does not reconstruct historical source
revisions or guarantee that today's matrix matches the exact data available at an
old prediction timestamp. The reused fingerprint identifies the prepared training
rows through V1's game/source-fingerprint/target logic.

Per-fold and pooled OOF metrics include MAE, RMSE, mean prediction error
(`prediction - actual`), mean actual margin, and mean predicted margin for V2,
V1, and benchmark. Improvements are `V1 metric - V2 metric`; positive means lower
V2 error. Pooled metrics come from individual games, never averages of fold metrics.
There is no significance test or assumption that V2 outperforms V1.

Only after evaluation completes does one new V2 pipeline fit all requested labeled
rows. Only this final V2 model is saved; fold models and a final V1 model are not saved.

## Artifact and inference

Model version: `spread_home_margin_ridge_matchup_v2`.
The joblib mapping stores model/matchup/matrix versions, target name, both ordered
feature contracts, raw/matchup/core counts (120/27/147), actual fitted transformed
count, alpha, training seasons/count/fingerprint, fitted pipeline, Python version,
and numpy/scikit-learn/scipy/joblib versions. Loading validates contracts, versions,
alpha, stage order/configuration, and fitted dimensions. Load only trusted joblib files.

```python
from nfl_quant.models.spread_home_margin_v2 import load_artifact, predict_home_margins

artifact = load_artifact(
    "artifacts/spread_home_margin_v2/spread_home_margin_ridge_matchup_v2.joblib"
)
predictions = predict_home_margins(artifact, logical_matrix_rows)
```

Each input mapping supplies the original logical 120 `MODEL_FEATURE_COLUMNS`.
No target or engineered matchup fields are required. Scheduled future rows remain
scoreable; nullable inputs follow the same V1 feature preparation and fitted imputer.
`validate_artifact` is also public.

## Run and outputs

Run from the repository after configuring the existing database environment:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\python.exe scripts/modeling/run_spread_home_margin_v2.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025
```

The CLI defaults to these seasons. `--output-dir` and `--artifact-dir` can override
locations; alpha is fixed. Historical training is deliberately not part of implementation
validation, which uses synthetic rows and mocked connections only.

Default outputs (already gitignored):

- `artifacts/spread_home_margin_v2/spread_home_margin_ridge_matchup_v2.joblib`:
  final validated inference artifact.
- `outputs/models/spread_home_margin_v2/metrics.json`: versions, counts, alpha,
  requested seasons, fold metrics, and pooled `aggregate_oof` metrics.
- `outputs/models/spread_home_margin_v2/walk_forward_predictions.csv`: ordered by
  kickoff/game ID, containing the exact columns below.
- `outputs/models/spread_home_margin_v2/manifest.json`: artifact metadata without
  the pipeline, with target and absolute artifact path.
- `outputs/models/spread_home_margin_v2/comparison.json`: nested V2/V1/benchmark
  aggregate metrics, absolute MAE/RMSE improvements, and per-season improvements.

```text
game_id,season,kickoff_at,home_team_id,away_team_id,actual_home_margin,
predicted_home_margin_v2,error_v2,absolute_error_v2,squared_error_v2,
predicted_home_margin_v1,error_v1,absolute_error_v1,squared_error_v1,
benchmark_predicted_home_margin,benchmark_error
```

Inspect counts and folds, paired errors and per-season improvements, manifest
contracts and fingerprint, then artifact inference. Counts depend on the current
corpus; no historical count or performance is hardcoded.

Weather remains outside this milestone, including roof, temperature, wind, and
precipitation. Injuries, QB data, rest/travel, market/odds/ATS data, totals, betting
decisions, new algorithms, and tuning are also outside scope. Product interactions
can magnify extreme standardized inputs and provide no guarantee of better prediction.
