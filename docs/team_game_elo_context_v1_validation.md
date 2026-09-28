# Team Game Elo Context V1 — Implementation & Live Validation

## Status and evidence provenance

This document records **POST-IMPLEMENTATION feature validation evidence**, not
methodology preregistration. Methodology was preregistered before implementation,
and implementation was frozen before live historical publication.

- Freeze tag: `team-game-elo-context-v1-freeze`
- Freeze commit: `d0d6a9b5f8866863f418e51866c672a3412516fb`
- Feature version: `team_game_elo_context_v1`
- Alembic revision: `3ae72b90c614`
- Parent revision: `29d1f30457b8`

The live results below record the completed validation supplied for this milestone.
No live operation was rerun to prepare this document.

## Frozen methodology reference

The authoritative contract remains
[Team Game Elo Context V1](team_game_elo_context_v1.md), unchanged.

| Constant | Frozen value |
| --- | ---: |
| INITIAL_RATING | 1500.0 |
| ELO_SCALE | 400.0 |
| K_FACTOR | 20.0 |
| HOME_FIELD_ADVANTAGE | 65.0 |
| SEASON_CARRYOVER | 0.75 |

The sole predictor is `pregame_elo_rating`. Historical replay begins in 2018.
These validation results do not reinterpret or retune the frozen contract.
The temporal guarantee remains game-order point-in-time safety over current
canonical history, not historical source-revision reconstruction.

## Offline implementation gate

HEAD / freeze commit: `d0d6a9b5f8866863f418e51866c672a3412516fb`.

The milestone comprised exactly these four commits:

- `86653b6` docs: preregister team game elo context v1
- `e98e1ff` feat: freeze team game elo replay contract
- `1467e3e` feat: add team game elo persistence contract
- `d0d6a9b` feat: add team game elo publication and validation

| Check | Realized result |
| --- | --- |
| Targeted pytest | 204 passed |
| Full pytest | 1752 passed |
| Ruff | passed |
| pip check | passed |
| git diff checks | passed |
| Working tree at offline gate | clean |
| Alembic code head | `3ae72b90c614` |

The version-wide transaction advisory lock is
`pg_advisory_xact_lock(736241908, 1)`. Its domain was checked against existing
repository publisher locks; no exact collision was found.

## Migration validation

Before migration, the database revision was `29d1f30457b8`.
Exactly `29d1f30457b8 -> 3ae72b90c614` was applied.
After migration, the database reported `3ae72b90c614 (head)`.

The migration created `features.team_game_elo_context`. Schema inspection
verified these **16 columns**:

```text
game_id
team_id
opponent_team_id
season
season_phase
week
target_kickoff_at
is_home
neutral_site
feature_version
pregame_elo_rating
games_prior
season_games_prior
source_fingerprint
created_at
updated_at
```

Primary key: `(game_id, team_id, feature_version)`.

Foreign keys:

- `game_id -> core.game.game_id`
- `team_id -> core.team.team_id`
- `opponent_team_id -> core.team.team_id`

Indexes:

- `ix_elo_context_season_version`
- `ix_elo_context_team_version_kickoff`

Verified checks enforce finite Elo, nonnegative counts,
`season_games_prior <= games_prior`, distinct team/opponent IDs,
regular/postseason phase, `season >= 2018`, and nullable/nonnegative week
semantics.

## Pre-publication state

For feature version `team_game_elo_context_v1`, the row count before first
publication was **0**. The first publication therefore began from an empty V1
feature table.

## First historical publication

Requested seasons: **2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025**.
Covered seasons: **2018–2025**.

| Publication field | Realized value |
| --- | ---: |
| target_games | 2227 |
| team_rows | 4454 |
| rows_changed | 4454 |

**4454 = 2 × 2227**. Because the V1 table was empty beforehand,
`rows_changed == team_rows` was expected for the first publication.

## Independent live validation

| Validator field | Realized value |
| --- | --- |
| feature_version | `team_game_elo_context_v1` |
| eligible_games | 2227 |
| expected_team_rows | 4454 |
| actual_team_rows | 4454 |
| violation_count | 0 |
| violations | `[]` |

### Rows by season

| Season | Team rows |
| --- | ---: |
| 2018 | 534 |
| 2019 | 534 |
| 2020 | 538 |
| 2021 | 570 |
| 2022 | 568 |
| 2023 | 570 |
| 2024 | 570 |
| 2025 | 570 |

### Diagnostics only

| Diagnostic | Realized value |
| --- | ---: |
| cold_start_rows | 32 |
| games_prior_max | 153 |
| season_games_prior_max | 20 |
| rating_min | 1328.582218429392 |
| rating_max | 1691.200290915223 |

These counters and rating ranges are **DIAGNOSTICS ONLY**. They are not evidence
of predictive value and must not be used to alter the frozen Elo methodology.

## Idempotence and persistence-clock gate

Before rerun, there were **4454 stored rows** and **4454 baseline keys**.

| Second publication field | Realized value |
| --- | ---: |
| target_games | 2227 |
| team_rows | 4454 |
| rows_changed | 0 |

Independent post-rerun validation reported:

| Validator field | Realized value |
| --- | --- |
| actual_team_rows | 4454 |
| expected_team_rows | 4454 |
| idempotence_baseline_checked | `true` |
| persistence_clock_violations | 0 |
| violation_count | 0 |
| violations | `[]` |

The semantic no-op produced zero INSERT/UPDATE/DELETE changes. Unchanged semantic
fingerprints retained their original `created_at` and their original
`updated_at`. No persistence-clock churn was observed.

This clock result comes from the explicit baseline comparison around the rerun.
The publisher's ordinary post-write semantic validation does not itself capture
or compare a pre-write persistence-clock baseline.

## Validated invariants and evidence boundary

The live evidence supports exactly two rows per eligible game, the exact expected
target population, full 2018–2025 replay coverage, zero validator violations,
deterministic semantic publication, storage idempotence, and persistence-clock
preservation for the validated corpus and rerun.

Offline synthetic tests separately established edge cases such as same-kickoff
batching, carryover gaps, and malformed-source rejection. The live corpus is not
claimed to independently exercise or prove every synthetic-only edge case.

## Interpretation boundary

This milestone validates feature correctness and publication behavior only.
It does not establish predictive improvement, lower MAE/RMSE, spread edge,
betting value, calibration improvement, market inefficiency, or model promotion.

No model performance was evaluated as part of this live validation. The planned
experiment, `spread_home_margin_elo_context_ablation_v1`, must be separately
preregistered before inspecting its model performance. This record adds no
experimental methodology beyond the existing preregistration.

## Final status

| Area | Status |
| --- | --- |
| Implementation | PASS |
| Migration | PASS |
| Historical publication | PASS |
| Independent validation | PASS |
| Idempotence | PASS |
| Persistence clocks | PASS |
| Feature foundation | COMPLETE |
| Predictive value | NOT YET EVALUATED |

No promotion decision is made here.
