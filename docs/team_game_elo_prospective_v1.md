# Team Game Elo Prospective V1

## Status and reserved identities

**DESIGN / PRE-IMPLEMENTATION**.

Feature version: `team_game_elo_prospective_v1`.
Reserved package: `src/nfl_quant/features/team_game_elo_prospective/`.
Reserved persistence table: `features.team_game_elo_prospective`.
These identities are reserved only; this document creates no package or table.

This is a separate prospective contract. Historical `team_game_elo_context_v1`
remains frozen, and its semantics are not expanded to scheduled games. No model
behavior changes in this milestone.

## Authorities and reference implementations

- [Historical Elo V1 contract](team_game_elo_context_v1.md)
- [Historical Elo implementation and live validation](team_game_elo_context_v1_validation.md)
- [Game Matrix V1](game_model_feature_matrix.md)
- [Elo promotion decision](spread_home_margin_elo_promotion_review_v1.md)

Implementation conventions come from
`src/nfl_quant/features/team_game_elo_context/` for canonical replay, explicit
coverage, semantic hashing, scope synchronization, and independent validation;
and `src/nfl_quant/features/team_game_pregame_pbp/` for strict prior-kickoff
history and temporal boundaries. Those existing packages remain unchanged.

## Purpose and model independence

Provide pregame Elo ratings for canonical scheduled NFL target games so future
prediction models can consume the same frozen Elo methodology used in the
historical ablation. The primary downstream consumer is the future
`spread_home_margin_ridge_elo_v1`, but this feature remains model-independent.

This layer does not train models, calculate spread predictions, use market data,
depend on Ridge, or use QB, injury, rest, travel, or weather features.

## Frozen methodology

Import/reuse authoritative constants from
`nfl_quant.features.team_game_elo_context.definitions`:

| Constant | Frozen value |
| --- | ---: |
| `INITIAL_RATING` | 1500.0 |
| `ELO_SCALE` | 400.0 |
| `K_FACTOR` | 20.0 |
| `HOME_FIELD_ADVANTAGE` | 65.0 |
| `SEASON_CARRYOVER` | 0.75 |
| `REPLAY_START_SEASON` | 2018 |

Do not redefine or tune new parameters. Prospective V1 changes target eligibility
only; it does not create a different Elo algorithm. Preserve historical V1's
base-10 win expectation, win/tie/loss outcome, zero-sum update, annual carryover,
and unrounded finite floating-point computation. HFA affects the expectation for
a non-neutral historical final, never the stored pregame rating itself.

Prospective rows use `feature_version=team_game_elo_prospective_v1`, not historical
`VERSION`. The historical methodology identity remains `team_game_elo_context_v1`.
The two contracts must remain distinguishable even though constants are shared.

## Canonical sources and replay coverage

Only `core.game` and `core.game_result` may influence Elo state. Canonical game
metadata comprise `game_id`, `season`, `season_phase`, `week`, `kickoff_at`,
`home_team_id`, `away_team_id`, `neutral_site`, and `game_status`. Eligible final
results supply `home_score` and `away_score`, joined by canonical `game_id`.

Do not source Elo from `models.game_feature_matrix`, stored historical
`features.team_game_elo_context`, `features.team_game_pregame_pbp`, markets, odds,
PBP, injuries, QB context, rest, travel, or weather. Stored historical Elo rows
are not an authoritative replay shortcut.

Replay complete canonical final history for all teams from 2018 through the
maximum target season/kickoff required by the request, including intervening
unrequested seasons. Explicit caller-verified coverage must distinguish a loaded
empty season from missing history; do not infer coverage from observed rows or
initialize ratings at the first requested season. Coverage itself is a loading
attestation, not a predictor or semantic fingerprint input.

## Target eligibility

Targets are exactly canonical games with integer `season >= 2018`,
`game_status == "scheduled"`, and `season_phase` in `regular`, `postseason`.

Require positive integer `game_id`, `home_team_id`, and `away_team_id`; distinct
home and away teams; timezone-aware `kickoff_at` normalized to UTC; non-null
boolean `neutral_site`; and `week` either null or a nonnegative integer. Boolean
values are not valid integer IDs, seasons, weeks, or counts. Duplicate canonical
game identities and malformed eligible metadata fail validation.

Preseason is excluded. Final, in_progress, postponed, and cancelled games are
excluded as prospective targets. An unexpectedly present `core.game_result` row
for a scheduled target is ignored for its feature construction and fingerprint.
The target outcome is never an input.

## History eligibility and strict cutoff

History contains only canonical games with `game_status == "final"`,
`season_phase` in `regular`, `postseason`, and `season >= 2018`. Require valid
canonical metadata and exactly one matching valid result. Scores are nonnegative
integers, not booleans; missing or duplicate results for eligible history fail
validation rather than silently dropping a game.

For each target, history membership requires:

```text
history.kickoff_at < target.kickoff_at
```

Equal kickoff is not prior history. A final game at or after the target kickoff
must not influence its rating, counts, or fingerprint. Do not filter history by
target teams: opponent histories influence ratings transitively.

Use historical V1 canonical ordering `(season, kickoff_at, game_id)` with UTC
instants. Validate that season ordering and kickoff ordering are compatible across
required history and target seasons. Reject overlapping season chronology that
would require using a later-season state for an earlier target or bypassing the
strict kickoff cutoff. Do not let a later target advance the state used to emit an
earlier target.

## No speculative scheduled updates

Scheduled games never update Elo state, increment `games_prior`, or increment
`season_games_prior`. No hypothetical result or expected result becomes an update.
An earlier scheduled target therefore cannot affect a later scheduled target's
ratings, counts, or cumulative final-history fingerprint.

If Week 6 and Week 7 are both scheduled at publication, Week 7 ratings do not
incorporate Week 6. After Week 6 becomes an eligible final, republishing Week 7 may
change its prospective ratings and provenance.

## Same-kickoff semantics

Within one exact kickoff timestamp, a team may appear at most once across the
combined set of eligible final-history games and eligible prospective scheduled
targets. Canonical participant integrity is checked first, before capturing
scheduled targets or applying final updates. If the same team appears in an
eligible FINAL game and a SCHEDULED target at that exact kickoff, fail closed.
Do not resolve this corruption by ordering the games or capturing the scheduled
target before the final update. This integrity clarification leaves the causal
rule unchanged: scheduled targets are captured from pre-timestamp state, and
equal-kickoff final outcomes do not influence those targets.

All scheduled targets with the same kickoff instant use the same pre-target Elo
state. No target in that group affects another. A team appearing in more than one
scheduled target at the same kickoff is an integrity failure.

Preserve historical V1's batching for earlier equal-kickoff final games: capture
the entire final batch from pre-batch state, then apply updates in deterministic
game-ID order. A team appearing in multiple finals at the same instant is an
integrity failure. When final and scheduled games share a kickoff, scheduled
ratings and fingerprints are captured before any final update at that instant.
Equal-time final outcomes cannot enter those scheduled targets.

## Season transitions and counts

Apply the exact historical annual transition:

```text
new_rating = 1500 + 0.75 * (old_rating - 1500)
```

Apply once for every season boundary crossed, including seasons with no final
games and a target season that has no prior final yet. If the latest final state
is from 2026 and the target is scheduled in 2027, apply 2027 carryover before
emitting the target. A target multiple seasons beyond the latest final requires
one transition for each skipped boundary. Repeated targets in one season must not
cause repeated carryover.

`season_games_prior` resets at each season boundary. `games_prior` remains lifetime
cumulative from 2018. Only strictly earlier eligible finals increment either count.
Regular and postseason games belong to their canonical season; no additional
transition occurs between those phases.

## Unseen teams and cold starts

A target team absent from eligible prior final history receives exactly:

```text
pregame_elo_rating = 1500.0
games_prior = 0
season_games_prior = 0
```

Do not infer a predecessor franchise, copy another team's rating, or apply manual
expansion-team overrides. This is the explicit cold-start definition, not a fallback
for missing or invalid input. Validate integer nonnegative counts,
`season_games_prior <= games_prior`, and the cold-start rating/count relationship.

## Prospective/historical equivalence

With identical canonical history strictly before target kickoff, converting a
synthetic target between a scheduled prospective target and a final historical
target must produce the same pregame `pregame_elo_rating`, `games_prior`, and
`season_games_prior` for HOME and AWAY, before applying the target result.
Feature versions and source fingerprints may differ because contracts differ.
Implementation must prove this equivalence with synthetic tests.

## Output grain and fields

Grain: one team entering one scheduled target game. Emit exactly two rows per
eligible target: HOME and AWAY. Unique key: `(game_id, team_id, feature_version)`.

Ordered semantic fields:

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
```

HOME has `team_id=home_team_id`, `opponent_team_id=away_team_id`, `is_home=True`;
AWAY is reciprocal with `is_home=False`. Metadata agree with the scheduled target.
The sole predictor is finite, non-null `pregame_elo_rating`, preserving historical
predictor meaning. Counts are diagnostics. No postgame rating, Elo delta, expected
win probability, or Elo difference is published as a predictor or output field.

## Fingerprint contract

Use deterministic SHA-256 over canonical compact JSON with sorted keys and finite
normalized scalars. Normalize aware timestamps to UTC before serialization. Use
the project's canonical serialization/hash helper.

The row fingerprint binds:

- Prospective feature version and historical methodology identity.
- All frozen parameter values and replay/annual-transition policy.
- Target semantic metadata, including game ID, scheduled status, season, phase,
  nullable week, target kickoff, participants, and neutral site.
- Row team/opponent identity and HOME/AWAY orientation.
- Pregame rating, lifetime count, and season count.
- Cumulative canonical semantic final history strictly before target kickoff.
- Every annual transition applied before the target, including skipped seasons.

Use a deterministic cumulative history chain: seed with methodology identity and
parameters, bind each entering-season transition, and bind eligible finals in
canonical order using their relevant game metadata and both result scores. Capture
the target's history digest before any equal-kickoff final updates. This includes
all teams' eligible history, not only the target participants' games.

Target results, future/equal-kickoff final outcomes, other scheduled targets,
persistence clocks, and IDs generated by persistence do not enter the fingerprint.
Canonical game/team IDs remain semantic inputs. Input list order cannot affect
output or fingerprints. Two same-kickoff scheduled targets may share a prior-history
digest but have distinct row fingerprints due to target metadata and orientation.
A requested scope change alone cannot change an otherwise identical target row.

## Temporal standard

Prospective V1 is **game-order point-in-time safe for the current canonical
snapshot**. Only final games with kickoff strictly earlier than the target may
affect its Elo state. Current canonical corrections to earlier finals may change
prospective ratings when republished.

This does not claim historical source-revision reconstruction or historical
availability-time reconstruction. Do not invent `available_at` timestamps or treat
persistence clocks as result availability. Earlier kickoff alone does not prove
that an outcome was historically available at another game's kickoff.

## Publication architecture

The future publisher uses one REPEATABLE READ transaction for the entire requested
publication scope and one transaction-scoped advisory lock in a dedicated,
non-colliding prospective Elo domain. The final numeric lock is deferred until
implementation audits repository lock domains. It must serialize overlapping
prospective publication requests.

Within the same snapshot and transaction:

1. Load requested scheduled targets.
2. Load required canonical final history from 2018 through the maximum target
   season/kickoff, with explicit coverage including empty seasons.
3. Build all candidate prospective rows.
4. Independently validate candidate rows.
5. Synchronize persistence for the requested season/version scope.
6. Read persisted rows for that scope.
7. Independently validate persisted rows.
8. Commit only if every check passes.

Any failure rolls back the entire requested scope. No per-target or per-team
queries, no stored-Elo replay shortcut, and no separate snapshots for validation.
An empty eligible target population still synchronizes and validates the requested
scope so stale rows can be removed; it does not justify modifying other seasons.

## Request scope and stale-target synchronization

The primary API accepts requested seasons, for example future CLI semantics
`--seasons 2026`. Require nonempty integer seasons >= 2018; normalize their order.
Requested seasons select output targets only. Desired persistence comprises all
currently eligible scheduled regular/postseason targets in those seasons.

Synchronize existing rows for `team_game_elo_prospective_v1` whose stored season is
requested against that desired set. Remove stale rows when targets become final,
in_progress, postponed, cancelled, or preseason, or move out of a requested season
through canonical correction. A requested old-season row moving to an unrequested
new season may be removed from the old scope; do not publish the new-season row
unless that season is requested.

Changes to kickoff, teams, orientation, neutral_site, season, phase, or week must
change or invalidate rows. Team changes require removing obsolete team keys as
well as publishing the new pair. Unrequested seasons and other feature versions
must not be silently modified. If desired game identity conflicts with persisted
rows in an unrequested season, fail closed before synchronization rather than
upserting across scope or leaving conflicting game identities. A correction
spanning both seasons can be reconciled by explicitly requesting both seasons.

## Idempotence and persistence design

Reserve the separate table `features.team_game_elo_prospective`; do not reuse
`features.team_game_elo_context`. Logical persistence fields are the complete
semantic field list above plus `created_at` and `updated_at`.

Primary key: `(game_id, team_id, feature_version)`. Plan foreign keys to `core.game`
and `core.team` for canonical game, team, and opponent identities. Plan checks for
team != opponent, season >= 2018, regular/postseason phase, nonnegative nullable
week, finite non-null Elo, nonnegative counts, and
`season_games_prior <= games_prior`. Required metadata are non-null except week;
kickoffs are timezone-aware, and orientation/neutral-site values are booleans.
No migration revision is assigned in this design.

A semantic no-op rerun reports `rows_changed = 0` and preserves both persistence
clocks. Actual semantic changes, including prior-history fingerprint changes, may
update the row and `updated_at`; retain `created_at` for an existing key. Compare
semantic values with null-safe guards. Count inserted, semantically updated, and
deleted rows in `rows_changed`. Persistence clocks are neither predictors nor
fingerprint inputs.

## Independent validator

The validator independently reconstructs prospective state and must not call the
production prospective builder or delegate replay to that builder's calculations.
Allowed sharing is limited to frozen constants, canonical serialization/hash
helper, UTC normalization helper, and generic field definitions.

Independently verify the exact scheduled target population, two rows per target,
unique grain, orientation, reciprocal opponents, metadata agreement, strict prior-
final cutoff, rating values, lifetime/season counts, season transitions, cold
starts, same-kickoff semantics, fingerprints, stale/extra rows, and missing rows.
When a caller supplies an idempotence baseline, also verify persistence clocks.
Do not manufacture that baseline from the same current persisted rows.

## Required synthetic tests

Implementation must cover at least:

- A scheduled target after historical finals; no history; new/unseen teams.
- Exact HOME/AWAY orientation and reciprocal opponents.
- Scheduled target results ignored for ratings and fingerprints.
- Scheduled targets never updating state or either count.
- Earlier scheduled targets not affecting later scheduled targets; earlier eligible
  finals affecting later scheduled targets.
- Equal-kickoff finals excluded; a final one microsecond earlier included; future
  finals excluded from earlier target state and fingerprints.
- Same-kickoff scheduled targets sharing pre-target state and duplicate teams at
  the same scheduled kickoff rejected.
- Historical same-kickoff final batching and duplicate-team integrity checks.
- The same team appearing in an eligible FINAL game and SCHEDULED target at the
  exact same kickoff is rejected.
- Skipped-season carryover and target-season carryover before the first final.
- Lifetime counts persisting, season counts resetting, and cold starts exactly 1500.
- Target neutral site not changing its stored pregame rating, while neutral site
  affects historical final update expectations.
- Canonical input shuffle invariance and prospective/historical pregame equivalence.
- Target metadata mutations changing fingerprints.
- Prior result corrections changing downstream fingerprints and ratings where
  applicable; future result changes not affecting earlier targets.
- Explicit complete history coverage, including empty seasons; missing coverage
  and overlapping season chronology rejected.
- Idempotent persistence with unchanged clocks and zero changed rows.
- Stale scheduled-to-final cleanup and other eligibility transitions.
- Schedule/team corrections, empty target scopes, cross-season cleanup, and
  requested/unrequested identity conflicts failing closed.
- One snapshot, both validation phases, and rollback on validation or write failure.

## Future live validation plan

No live publication occurs in this design milestone. Implementation must pass all
offline gates before any live write. Subsequent live validation must establish the
expected scheduled target count for a chosen season/current slate, exactly two
rows per target, zero invariant violations, and a semantic no-op rerun with
`rows_changed = 0` and unchanged persistence clocks.

Prior-final mutation effects must be demonstrated only with synthetic/test
canonical data in controlled tests, never by editing production data. No current
scheduled-game count is prescribed here because the live schedule changes.

## Downstream model boundary and exclusions

This milestone provides prospective Elo context only; it does not implement
`spread_home_margin_ridge_elo_v1`. That future candidate joins a scheduled
`game_matrix_v1` row with HOME and AWAY prospective Elo to form exactly 120 Matrix
predictors plus `home_pregame_elo_rating`, then `away_pregame_elo_rating`: 122 raw
predictors. No target label is needed.

Missing prospective Elo must fail closed. No silent 1500 fallback and no silent
120-feature fallback inside the candidate. A valid unseen-team cold start is
distinct from missing context.

Out of scope: Elo parameter tuning, Elo differential, expected-win-probability
features, MOV Elo, dynamic K, QB/injury adjustments, rest, travel, weather, markets,
ATS, calibration, EV, Kelly, model training, model artifacts, and champion activation.
Historical Elo V1, Game Matrix V1, and spread model code remain unchanged.

## Implementation checkpoints and release sequence

1. **Checkpoint 1:** Pure deterministic prospective replay/builder, fingerprint,
   and synthetic tests.
2. **Checkpoint 2:** Migration and repository persistence contract.
3. **Checkpoint 3:** Publisher, independent validator, and CLIs.

Then complete, in order: full offline gate; implementation freeze tag;
migration-only live gate; first live prospective publication; independent live
validation; idempotence/clock gate; results/validation documentation; PR to main.
Only after this foundation is merged may implementation of
`spread_home_margin_ridge_elo_v1` begin.

## Design freeze

Once this design document is committed, prospective V1 semantics are frozen.
Implementation may fix bugs required to satisfy this document. Changes to Elo
methodology, target eligibility, history cutoff, season transition semantics, or
output predictor meaning require an explicit design revision/new version.
