# Spread Home Margin — Venue & Travel Context Ablation V1

## Status

Pre-registered before observing live experiment results.

Experiment version:

`spread_home_margin_venue_travel_context_ablation_v1`

Pre-registration commit:

`2ae2f54`

Implementation checkpoints before first live result:

- dataset contract: `162a34b`
- evaluation contract: `613f178`
- runner / CLI: `222cb17`

The experimental design and promotion gate were frozen before the first
historical model run.

---

## Goal

Measure whether Venue & Travel Context V1 adds incremental predictive signal
for NFL home scoring margin beyond the frozen Game Matrix V1 predictors.

This is a controlled information ablation.

The estimator architecture, preprocessing, temporal folds, target,
bootstrap methodology, and promotion gate remain fixed.

---

## Data versions

Game matrix:

`game_matrix_v1`

Game Venue Context:

`game_venue_context_v1`

Team Travel Context:

`team_game_travel_context_v1`

Venue resolution uses the canonical Venue & Travel Context V1 state,
including the frozen game-venue corrections.

The temporal standard is:

`current canonical core.game chronology and canonical Venue & Travel Context V1 resolution; includes frozen game venue corrections; no historical source-revision reconstruction`

---

## Historical cohort

Cohort:

`primary_canonical_venue_travel`

Requested seasons:

2018-2025

Walk-forward OOF test seasons:

2019-2025

Each eligible Matrix V1 game requires:

- exactly one Game Venue Context V1 row
- exactly one home Team Travel Context V1 row
- exactly one away Team Travel Context V1 row

Missing, duplicate, misoriented, version-mismatched, kickoff-mismatched,
venue-mismatched, or lineage-inconsistent context rows fail the run.

Venue & Travel treatment values must be complete and finite.

No Venue & Travel value is silently imputed or used to exclude a game.

---

## CONTROL

CONTROL is exactly the original frozen Game Matrix V1 contract.

Raw predictors:

120

Use exactly:

`MODEL_FEATURE_COLUMNS`

---

## TREATMENT

TREATMENT is CONTROL plus exactly eight ordered Venue & Travel predictors.

Raw predictors:

128

Exact additional order:

1. `venue_elevation_m`
2. `international_venue_flag`
3. `home_distance_from_home_anchor_km`
4. `home_timezone_shift_from_home_anchor_hours`
5. `home_absolute_timezone_shift_from_home_anchor_hours`
6. `away_distance_from_home_anchor_km`
7. `away_timezone_shift_from_home_anchor_hours`
8. `away_absolute_timezone_shift_from_home_anchor_hours`

No venue IDs, names, countries, anchor IDs, fingerprints, weather, roof,
surface, neutral-site flag, Rest Context interactions, or market fields are
treatment predictors.

---

## Frozen estimator

Both arms receive separate fresh instances of:

`SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)`

then:

`StandardScaler()`

then:

`Ridge(alpha=10.0, solver="svd")`

All preprocessing is fit only on the training fold.

No alpha tuning, estimator change, feature selection, interaction search,
or treatment-specific preprocessing is allowed.

---

## Walk-forward validation

Expanding-season folds:

```text
2018      -> 2019
2018-2019 -> 2020
2018-2020 -> 2021
2018-2021 -> 2022
2018-2022 -> 2023
2018-2023 -> 2024
2018-2024 -> 2025