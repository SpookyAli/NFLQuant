# Spread Home Margin — Elo Context Ablation V1 — Results

## Status

Experiment: `spread_home_margin_elo_context_ablation_v1`.
Cohort: `primary_canonical_chronology`.

The methodology was preregistered before implementation. The dataset contract and
all evaluation, bootstrap, and promotion logic were frozen before historical
execution. The first historical run occurred only after the freeze tag. No
historical CONTROL/TREATMENT result was observed before that freeze.

This document records the supplied first frozen historical results after the
pre-result freeze. It does not alter the
[authoritative preregistration](spread_home_margin_elo_context_ablation_v1.md)
or its methodology.

## Freeze provenance

| Milestone | Commit or tag |
| --- | --- |
| Preregistration commit | `175ca64` |
| Dataset contract commit | `bc19da598337925f1761094514971c3f1cd3a990` |
| Evaluation/runner freeze commit | `db26ef589467658867e9b346df4bf79af57c1c4a` |
| Freeze tag | `spread-home-margin-elo-context-ablation-v1-freeze` |
| Peeled tag commit | `db26ef589467658867e9b346df4bf79af57c1c4a` |

## Artifact identity

Exact first-run artifact SHA256 values:

| Artifact | SHA256 |
| --- | --- |
| `metrics.json` | `B5ED2880F2172B16A866CAB3E65DE8108818F9591D7C981ADA18B1DAC0478A76` |
| `manifest.json` | `BDAA49B0DC79DBD103975074872E3AF5269F0F75578141DCEFC7A4A144F2B929` |
| `walk_forward_predictions.csv` | `DC05001C27F4C9D099F0BA29F672AE879E4EC7464B7CCFD84E359DAA60F35CCD` |

Experiment semantic data fingerprint (`experiment_data_fingerprint`):

```text
f58730dd878538883fc93def9f2122d0c6b912ebb46473233e7a9b5b239c6dbd
```

Artifact SHA256 identifies the realized files byte-for-byte. The
`experiment_data_fingerprint` identifies the frozen semantic experiment population
and source inputs according to the preregistered fingerprint contract.

## Realized population

| Population measure | Realized count |
| --- | ---: |
| `matrix_games` | 2227 |
| `joined_games` | 2227 |
| `elo_team_rows` | 4454 |
| `cold_start_team_rows` | 32 |
| OOF games | 1960 |

Requested seasons: **2018–2025**. OOF test seasons: **2019–2025**.
No game was excluded due to missing Elo coverage.

| Season | Games |
| --- | ---: |
| 2018 | 267 |
| 2019 | 267 |
| 2020 | 269 |
| 2021 | 285 |
| 2022 | 284 |
| 2023 | 285 |
| 2024 | 285 |
| 2025 | 285 |

## Feature contract

CONTROL used **120 raw Game Matrix V1 predictors**. TREATMENT used **122 raw
predictors**, appending exactly these columns in this order:

1. `home_pregame_elo_rating`
2. `away_pregame_elo_rating`

The observed transformed widths were consistently **228 for CONTROL** and
**230 for TREATMENT** across folds. These widths are diagnostics only.

No Elo differential, win probability, counts, cold-start indicator, or HFA-adjusted
rating was added.

## Aggregate OOF results

Improvement convention:
**positive = CONTROL error metric - TREATMENT error metric**.

The authoritative values below are unrounded pooled results over all 1960 paired
OOF games, not averages of fold metrics.

| Metric | CONTROL | TREATMENT | Improvement |
| --- | ---: | ---: | ---: |
| MAE | 11.06074135802531 | 10.949409316437436 | 0.11133204158787535 |
| RMSE | 14.176556215118117 | 14.041122893571284 | 0.13543332154683263 |

## Paired bootstrap

Frozen procedure: **20,000 resamples**, **seed 42**, **95% CI**, **paired game-level
percentile**. The arms were paired, not independently resampled; both quantities
used the same sampled game indices.

| Quantity | `observed_mean_improvement` | `bootstrap_mean_improvement` | 95% CI |
| --- | ---: | ---: | --- |
| MAE | 0.11133204158787534 | 0.11159029387282313 | [0.014838794382581377, 0.20742799806924175] |
| Mean squared error | 3.8216140080324768 | 3.8282597154593714 | [0.9201938243676985, 6.743232189954076] |

Observed means describe the original paired differences; bootstrap means describe
the means across bootstrap replicate means. Both lower confidence bounds are
strictly above zero. The MSE bootstrap interval is **not an RMSE interval**.

## Season-by-season results

| OOF test season | MAE improvement | RMSE improvement |
| --- | ---: | ---: |
| 2019 | +0.3004059539580979 | +0.3629943719675701 |
| 2020 | +0.05930424143704727 | +0.22075853551202584 |
| 2021 | +0.20244119265963612 | +0.22141862285564784 |
| 2022 | -0.1100954481236407 | -0.2368204611045499 |
| 2023 | -0.0012781272496731333 | -0.036969063487960696 |
| 2024 | +0.19784677536510742 | +0.18773286846445814 |
| 2025 | +0.13894341580728664 | +0.18068355467443808 |

TREATMENT improved MAE in **5 / 7** test seasons and RMSE in **5 / 7** test seasons.
Season-direction counts are descriptive only and were not promotion gates.

## Promotion gate

| Preregistered condition | Value | Result |
| --- | ---: | --- |
| Aggregate MAE improvement > 0 | 0.11133204158787535 | PASS |
| Aggregate RMSE improvement > 0 | 0.13543332154683263 | PASS |
| Paired MAE CI lower bound > 0 | 0.014838794382581377 | PASS |
| Paired MSE CI lower bound > 0 | 0.9201938243676985 | PASS |

**The treatment satisfies the preregistered promotion-eligibility gate.**
Promotion eligibility is **TRUE**. Automatic promotion is **FALSE**.
Eligibility means later consideration only.

## Interpretation

The exact two-feature Team Game Elo Context V1 representation added incremental
linear predictive signal beyond frozen Game Matrix V1 under the frozen Ridge
architecture on this 2019–2025 OOF population.

The observed improvement was positive on pooled MAE and RMSE, and both
preregistered paired-bootstrap lower confidence bounds were above zero. The
treatment improved both MAE and RMSE in five of seven test seasons.

2022 was materially negative relative to CONTROL. 2023 was approximately
neutral/slightly negative. This demonstrates temporal variation rather than
universal season-by-season dominance.

## Limitations

These conclusions apply to this exact two-feature representation, historical
population, and frozen Ridge architecture. They do not establish that Elo
parameters are optimal, that Elo is universally superior, or that nonlinear Elo
variants would behave the same.

This experiment does not establish market edge, ATS profitability, probability
calibration improvement, betting profitability, or improved fair pricing. It does
not establish that production replacement is automatically warranted.

The temporal standard remains **current canonical game-order chronology**.
There is **no historical source-revision reconstruction**. Game-order safety does
not establish historical result-availability-time safety, and these results do
not strengthen the temporal guarantees of either source.

## Decision status

| Item | Status |
| --- | --- |
| Feature foundation | VALIDATED |
| Experiment | COMPLETE |
| Promotion gate | PASSED |
| Promotion eligibility | TRUE |
| Automatic promotion | FALSE |
| Production champion decision | NOT MADE IN THIS DOCUMENT |

Any champion replacement or production-model change requires a separate explicit
review/decision.

## Reproducibility

Recorded first-run environment and frozen settings:

| Component | Version or setting |
| --- | --- |
| Python | 3.14.6 |
| numpy | 2.4.6 |
| scikit-learn | 1.8.0 |
| scipy | 1.18.1 |
| joblib | 1.5.3 |
| Baseline | `spread_home_margin_ridge_v1` |
| Matrix | `game_matrix_v1` |
| Elo | `team_game_elo_context_v1` |
| Ridge alpha | 10.0 |
| Solver | `svd` |
| Bootstrap | 20000 / seed42 / paired percentile |

## Methodology preserved after observation

After results were observed:

- No methodology parameter was changed.
- No Elo parameter was retuned.
- No feature was added or removed.
- No bootstrap setting was changed.
- No promotion threshold was changed.

Future Elo variants require new preregistration.
