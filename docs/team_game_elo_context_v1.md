# Team Game Elo Context V1

## Status and purpose

**DESIGN / PRE-IMPLEMENTATION.**

`TEAM_GAME_ELO_CONTEXT_VERSION = "team_game_elo_context_v1"`.

Provide a deterministic pregame opponent-adjusted team-strength signal derived
only from prior canonical NFL game results. This milestone defines the feature
foundation only. No historical Elo values have been observed for this milestone,
no model performance has been observed for it, and no claim is made that Elo
improves prediction. A later separately pre-registered experiment must test that
hypothesis. This document creates no implementation, migration, or ablation.

The feature remains separate from frozen `team_game_pregame_context_v1`,
`game_matrix_v1`, and `game_matrix_v2`. None of those contracts changes.

## Reference conventions

Repository references, used for contracts and conventions rather than performance:

- [Spread baseline](spread_home_margin_baseline_v1.md): frozen 120-column Ridge boundary.
- [Nonlinear baseline](spread_home_margin_nonlinear_v1.md): explicit experiment separation.
- [Pregame PBP](team_game_pregame_pbp_features.md): strict earlier-kickoff history and temporal limits.
- [Rest Context](rest_context_v1.md): canonical chronology, integrity checks, semantic publication.
- [Integrated context](team_game_pregame_context_v1.md): versioned team-game grain and provenance.
- `src/nfl_quant/models/game_feature_matrix/definitions.py`: authoritative Matrix V1 predictor order.
- `src/nfl_quant/features/team_game_pregame_pbp/definitions.py`: versioned feature conventions.
- `migrations/versions/0004_create_core_game_tables.py`: canonical game/result schema.

## Canonical source boundary

Only `core.game` and `core.game_result` supply rating inputs. Join results by
`game_id`; require exactly one result per eligible final game.

Required `core.game` fields:
`game_id`, `season`, `season_phase`, `week`, `kickoff_at`, `home_team_id`,
`away_team_id`, `neutral_site`, `game_status`.

Required `core.game_result` fields: `game_id`, `home_score`, `away_score`.

The schema permits a NULL `week`; preserve it as metadata. Kickoffs must be aware
and normalized to UTC, participants must be non-null and distinct, and
`neutral_site` must be a non-null boolean. Scores must be nonnegative integers,
not booleans. Missing/duplicate results for an otherwise eligible final game,
duplicate game identities, malformed fields, or invalid chronology fail validation;
they do not silently become cold starts or omitted rating updates.

Do not source ratings from `models.game_feature_matrix`, market lines, odds,
raw schedules, PBP, injuries, QB context, rest context, travel context, or weather.
The rating layer is upstream and model-independent. Canonical IDs identify teams;
no manual franchise remapping or rating overrides are introduced.

## Eligible history and target population

V1 historical targets and updating history are canonical games with season >= 2018,
`game_status=final`, and `season_phase` in `regular`, `postseason`.
Preseason, scheduled, in-progress, postponed, and cancelled games are excluded from
both publication targets and rating updates in this V1 contract. Publication of
prospective scheduled targets is outside this milestone.

Every eligible target yields two pregame rows. Capture those rows before applying
its outcome. Its final scores are needed for the subsequent state update, never
for its own pregame predictor. Regular and postseason games share the same update
rule; postseason belongs to its canonical NFL season, not its calendar year.

Requested publication seasons select output rows only. Load and replay the complete
eligible canonical corpus from 2018 through the latest requested season, including
unrequested intervening seasons and all teams. Do not initialize at the first
requested season or filter history to requested teams: opponents' histories affect
team strength transitively. An empty historical season contributes no outcomes.

## Frozen parameters

| Constant | Frozen value |
| --- | ---: |
| `INITIAL_RATING` | 1500.0 |
| `ELO_SCALE` | 400.0 |
| `K_FACTOR` | 20.0 |
| `HOME_FIELD_ADVANTAGE` | 65.0 |
| `SEASON_CARRYOVER` | 0.75 |

These parameters are design choices, never tuned against model OOF results.
There is no margin-of-victory multiplier, dynamic K, playoff-specific K,
team-specific home advantage, QB adjustment, market adjustment, or manual team
rating override. Score magnitude beyond win/tie/loss does not affect the update.

## Expectation and update formula

For a non-neutral game:

```text
home_adjusted_rating = home_pregame_elo + HOME_FIELD_ADVANTAGE
```

For a neutral game:

```text
home_adjusted_rating = home_pregame_elo
```

For both:

```text
expected_home = 1 / (1 + 10 ** (
    (away_pregame_elo - home_adjusted_rating) / ELO_SCALE
))
expected_away = 1 - expected_home

home_result = 1.0 if home_score > away_score
home_result = 0.5 if home_score == away_score
home_result = 0.0 if home_score < away_score
away_result = 1 - home_result

delta = K_FACTOR * (home_result - expected_home)
home_postgame_elo = home_pregame_elo + delta
away_postgame_elo = away_pregame_elo - delta
```

Within each game the rating update is zero-sum. The +65 adjustment affects the
expectation only; it is not added to the stored home pregame rating or carried
into the team's persistent rating state. Expected probabilities and postgame
ratings are intermediate calculations, not model predictors. Compute with
floating-point arithmetic without intermediate rounding; require finite results.

## Season boundary and cold start

The feature corpus begins at season 2018. Before the first eligible 2018 game,
all teams start at 1500.0. No pre-2018 backfill is assumed: this is a deliberate
cold-start boundary.

At every subsequent NFL season boundary, before processing any eligible game in
the new season, apply to every existing team's rating:

```text
rating = INITIAL_RATING + SEASON_CARRYOVER * (previous_rating - INITIAL_RATING)
```

Apply exactly once per team per season transition, not once per game or publication
request. If replay spans an empty season or an inactive team, apply each intervening
annual transition once. A team first encountered without previous rating history
starts at 1500.0. The formula leaves a never-played team's neutral prior unchanged.
No extra regression occurs between regular season and postseason.

`games_prior` counts the team's strictly earlier eligible games since 2018 and
never resets at season boundaries. `season_games_prior` counts strictly earlier
eligible games in the target's canonical season and resets to zero each season.
For a team without history, `pregame_elo_rating=1500.0`, `games_prior=0`, and
`season_games_prior=0`. This neutral prior is an explicit model definition,
not missing-value imputation. No nullable Elo predictor is introduced.

## Ordering, same-time games, and temporal standard

Canonical processing order is `(season, kickoff_at, game_id)`, with aware kickoff
instants normalized to UTC. Week and persistence clocks never determine history.
Validate that season ordering does not place a used prior-season result at or
after a new-season target kickoff; inconsistent overlapping season chronology
fails instead of bypassing the strict timestamp rule.

Process equal-kickoff games as a batch. Capture both team perspectives for every
game in the batch from the state before any result in that batch. Only then apply
the batch's updates in deterministic game-ID order. A team appearing in multiple
eligible games at the same instant is an integrity failure, following the canonical
chronology convention; do not use game ID to manufacture a temporal predecessor.
Disjoint simultaneous games therefore cannot influence each other's features or
pregame history fingerprints.

No result with `kickoff_at >= target_kickoff_at` may influence a target's pregame
rating. Target-result changes may affect later features, not the target's own
pregame rating. Capture diagnostics before the batch updates as well.

V1 is **game-order point-in-time safe**, not **historical source-revision
reconstructed**. It uses the current canonical outcomes of strictly earlier
eligible games. It does not establish when a historical correction was available
or when an earlier-kickoff game actually ended. Kickoff order is not evidence of
result availability before another game's kickoff. Do not infer unavailable
historical timestamps or use `created_at`, `updated_at`, `recorded_at`, or ingestion
clocks as availability proxies. The nullable canonical result `available_at` does
not supply a reconstructed revision archive and is not used by this V1 contract.

## Feature grain and exact predictor contract

Future table: `features.team_game_elo_context`.
Versioned key: `(game_id, team_id, feature_version)`.
Exactly two rows per eligible game: HOME and AWAY.

Identity/context fields:
`game_id`, `team_id`, `opponent_team_id`, `season`, `season_phase`, `week`,
`target_kickoff_at`, `is_home`, `neutral_site`, `feature_version`.

The complete ordered predictor contract is:

```text
PREDICTORS = ("pregame_elo_rating",)
```

`pregame_elo_rating` is finite, non-null, and unadjusted for home advantage.
Diagnostics are exactly `games_prior` and `season_games_prior`, both nonnegative
integers. V1 does not add the optional `season_regression_applied` field; season
regression is checked by replay. Store `source_fingerprint` as provenance and
`created_at`/`updated_at` as persistence clocks. None of these identity, diagnostic,
provenance, or persistence fields silently becomes a predictor. Do not store
postgame Elo as a model predictor or add arbitrary performance statistics.

## Deterministic semantic fingerprint

Use the project's canonical JSON / SHA-256 utility and UTC timestamp normalization.
Freeze a conservative cumulative history-hash design:

1. Seed the history hash with feature version, all five Elo parameters, the 2018
   cold-start boundary, and the season-transition and same-kickoff policies.
2. Before a target batch, the history hash covers only strictly earlier eligible
   games in canonical order and all season transitions already applied. Each prior
   game contributes its required canonical game fields and exact home/away scores.
   Append explicit ordered season-transition evidence before each new season.
3. Hash each feature row's target identity/context, feature version, frozen
   parameters, pre-batch history hash, exact pregame rating, and both prior counts.
4. Only after every row in the batch is captured, extend history with that batch's
   game/result evidence for subsequent targets.

The target's own scores and equal/future-kickoff results never enter its pregame
fingerprint. Relevant identity/order, teams, neutral-site status, prior scores,
parameters, season policy, feature version, or realized pregame value changes must
change semantic provenance. A score correction preserving win/tie/loss can change
later fingerprints even when ratings remain equal. Corrections changing eligibility
alter the ordered history sequence or target population.

A correction to an unrelated strictly earlier game may conservatively invalidate
later fingerprints through the global history hash. This is acceptable in V1;
minimal invalidation is not a goal. Input row order, equivalent UTC representations,
and persistence-clock changes must not change fingerprints. Exclude storage IDs
other than canonical semantic identities, all persistence/ingestion clocks, and
all fitted or imputed values. No history hash may be based on the full future
corpus and then attached to earlier rows.

## Future database and publisher contract

No migration is created now. The future migration must be the next Alembic revision
after current main at implementation time; no revision ID is assigned here.
Plan game/team/opponent foreign keys, the unique versioned team-game key,
distinct team/opponent IDs, valid orientation metadata, finite/non-null pregame
Elo, and nonnegative integer prior counts with `season_games_prior <= games_prior`.
Match canonical metadata nullability, including nullable `week`. Cross-row
cardinality, reciprocity, and chronology belong in application validation.

The future publisher uses one REPEATABLE READ transaction for a requested
publication scope, with a transaction-scoped advisory lock using existing publisher
conventions and a version-scoped lock domain to serialize overlapping requests.
Load both canonical sources from the same snapshot, replay the required 2018-based
history, build all desired requested-season rows, and validate before writing.
No queries per target and no reuse of stored Elo rows as an authoritative history
shortcut. Only the Elo feature table may be written.

Upsert only changed semantic rows using null-safe comparisons. Preserve
`created_at` on updates and preserve `updated_at` on semantic no-op reruns.
Synchronize stale requested-season/version rows when canonical eligibility changes,
consistent with existing context publishers. Include deletions in changed-row
counts. Validate before synchronization; any validation/write failure rolls back
the whole requested publication scope, never leaving a partial feature population.
Other versions/seasons are not silently overwritten. Earlier source corrections
require republishing affected later seasons; a request for one season does not
claim to refresh unrequested downstream seasons.

## Validation and synthetic tests before live publication

An independent read-only validator should replay canonical history without calling
the publisher's builder. Shared constants, canonical serialization, and UTC helpers
are allowed; independently check calculations and selection. Synthetic/offline
tests must precede any live publication and cover:

- Exactly two rows per eligible game, unique keys, reciprocal opponents, HOME/AWAY
  orientation, same version, target kickoff, season, phase, and neutral-site metadata.
- Final regular/postseason eligibility, exclusions of all other states/phases,
  missing/duplicate results, invalid scores/identities, and malformed timestamps.
- The exact five frozen constants, cold-start 1500.0 and zero counts, with no
  pre-2018 dependence; finite/non-null ratings for both perspectives.
- `games_prior` monotonicity by team, season-count reset, and one annual carryover
  before the first eligible game of each season, including gaps and inactive teams.
- Independent hand-calculated expectation/update fixtures for home wins, away wins,
  and ties using 0.5; fixed +65 HOME adjustment only for non-neutral games, zero HFA
  at neutral sites, and zero-sum per-game changes within floating-point tolerance.
- Capture before update; mutating a target's own result cannot change its pregame
  row but may change later rows. Future results cannot change earlier rows.
- Same-time disjoint games sharing pre-batch state, rejection of repeated teams at
  equal kickoff, UTC-equivalent timestamps, shuffled inputs, and season overlap.
- Replaying a later requested season from 2018 matches that season in a full replay;
  do not drop unrequested seasons or opponent history.
- Deterministic rows/fingerprints, each semantic mutation, conservative unrelated
  prior correction invalidation, exclusion of persistence clocks and future outcomes.
- Repeatable-read snapshot and advisory-lock scope, validation-before-write,
  rollback on failure, stale-row synchronization, and no-op timestamp preservation.

Validation reports distinguish eligible games, expected/stored rows, cold starts,
violations, and publication/no-op counts. Rating tolerances must be explicit for
numeric comparisons; they must not round or modify stored semantic values.

## Later ablation boundary and non-goals

Planned experiment name only: `spread_home_margin_elo_context_ablation_v1`.
A separate future pre-registration must freeze its evaluation and promotion
contract before implementation or observing model performance.

Planned CONTROL: frozen `game_matrix_v1`, exactly the existing 120 predictors in
source order, using `spread_home_margin_ridge_v1`.
Planned TREATMENT: those exact 120 followed by `home_pregame_elo_rating` and
`away_pregame_elo_rating`, for **122 raw predictors**.

Do not include Elo difference, expected win probability, postgame rating,
`games_prior`, `season_games_prior`, or other diagnostics in that planned V1 test
unless a separate future pre-registration changes the hypothesis. The question is
whether opponent-adjusted strength adds incremental linear signal beyond Matrix
V1; no result is presumed and no ablation is implemented here.

Non-goals: model training, model evaluation, hyperparameter search, HGB, matchup
interaction V2, market prices, ATS evaluation, EV/Kelly, weather, injury/QB/rest/
travel features, prediction persistence, and production promotion. Existing frozen
experiments and integrated/matrix contracts remain unchanged.

This design must be frozen before feature implementation and live publication.
There are no historical Elo values, predictive results, or promotion conclusions
in this document.
