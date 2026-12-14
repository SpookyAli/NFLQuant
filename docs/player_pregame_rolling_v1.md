# PA-02 — Player Pregame Rolling Form V1

Pure, deterministic rolling form over supplied player-game statistics. Feature
version: `player_pregame_rolling_v1`. No database, historical-version selection,
publication, identity resolution, model or MEM-02 workflow is invoked.

## Input contract

Call `calculate_player_pregame_rolling(history, contexts)` from
`nfl_quant.features.player_pregame_rolling.calculator` with iterables of mappings.
The calculator reuses [PA-01](player_game_usage_v1.md) validation and per-game
arithmetic, including the existing PP-02/PP-03 seven-stat contract.

Each historical row requires:

- `game_id`, `player_id`, `team_id`: supplied positive signed-BIGINT identities.
- `targets`, `receptions`, `receiving_yards`, `receiving_tds`, `carries`,
  `rushing_yards`, `rushing_tds`: all seven source statistics.
- `season`: integral season in [1920, 32767].
- `season_phase`: `regular`, `preseason` or `postseason`.
- `kickoff_at`, `completed_at`, `available_at`: timezone-aware datetimes.

`available_at` is when the supplied statistic version became available, not when
some different version first existed. Require
`kickoff_at < completed_at <= available_at`. No missing clock is inferred from
ingestion time, kickoff or the current time. `completed_at` is caller-supplied;
this module does not derive actual completion from scheduled kickoff.

Each prediction context requires the same three identities, `season`,
`season_phase`, target `kickoff_at`, and `information_cutoff_at`. Require
`information_cutoff_at <= kickoff_at`. These names follow existing pregame/game
contracts; raw NFLverse season codes must be normalized by the caller.

All timestamps normalize to UTC, including returned timestamps. Naive, missing,
non-datetime and nonrepresentable UTC timestamps are rejected. All input rows
are validated even if ineligible or there are no prediction contexts.

PA-01's strict integer validation is reused: supported integral scalars normalize
to Python integers; booleans (including NumPy booleans), floats, strings and None
are rejected. Counts are nonnegative signed-32-bit integers; yardage is signed
32-bit. Missing statistics never become zero. Additional metadata is ignored;
supplied derived PA-01 values are recalculated from the seven source fields.
Inputs and nested metadata are never mutated.

The caller supplies one coherent selected statistic version per player-game.
History is unique at `(game_id, player_id)`; duplicates are rejected even if team,
season, availability, values or version metadata differ. Multiple prediction
contexts are allowed at the output grain
`(game_id, player_id, information_cutoff_at)`. Duplicate contexts are rejected,
including equal cutoff instants expressed in different timezones. Team, season
or target kickoff differences do not disambiguate that key. Invalid input raises
`ValueError`; no partial result is returned.

## Eligibility and ordering

For each context, include history only when:

- Player and season match, and both season phases are `regular`.
- Historical `game_id` differs from the target game.
- Historical `kickoff_at < target kickoff_at`.
- Historical `completed_at < information_cutoff_at`.
- Historical `available_at < information_cutoff_at`.

Completion or availability exactly at cutoff is excluded. Target cutoff exactly
at target kickoff is allowed. Future games, unavailable versions, other seasons,
preseason and postseason are excluded. Nonregular targets receive empty windows.
Same-season history from the player's previous teams is retained; team is not a
history filter. Missing rows imply neither participation nor inactivity.

Eligible history is ordered by `(kickoff_at, game_id)` ascending. Equal kickoffs
use game ID as a deterministic tie-break; this does not validate actual schedule
integrity. Latest windows take the tail of that order. Returned contexts sort by
`(target_kickoff_at, game_id, player_id, information_cutoff_at)`.

## Windows and output schema

Returns freshly constructed dictionaries; no contexts returns `[]`. Every row
has 60 fields:

- Nine metadata fields: `game_id`, `player_id`, `team_id`, `season`, `season_phase`,
  `target_kickoff_at`, `information_cutoff_at`, `feature_version`,
  `source_feature_version` (the reused `player_game_usage_v1` contract).
- Three observed-game counts: `l3_games`, `l5_games`, `season_games`.
- Sixteen aggregates for each of the `l3`, `l5` and `season` prefixes below.

`l3` uses the latest three eligible observations, `l5` the latest five, and
`season` every eligible observation in the same regular season. Partial windows
use all available observations. Counts represent supplied eligible player-game
observations, not weeks, team games, certified participation or health.
Observed zero-stat rows count; absent rows are never fabricated or zero-filled.
Empty windows have count 0 and all sixteen aggregates None.

For prefix `w` and selected observation count `n`:

| Output name | Formula | Unit |
| --- | --- | --- |
| `w_avg_targets` | sum(targets) / n | targets/observation |
| `w_avg_receptions` | sum(receptions) / n | receptions/observation |
| `w_avg_carries` | sum(carries) / n | carries/observation |
| `w_avg_opportunities` | sum(targets + carries) / n | opportunities/observation |
| `w_avg_touches` | sum(receptions + carries) / n | touches/observation |
| `w_avg_receiving_yards` | sum(receiving_yards) / n | yards/observation |
| `w_avg_rushing_yards` | sum(rushing_yards) / n | yards/observation |
| `w_avg_scrimmage_yards` | sum(receiving_yards + rushing_yards) / n | yards/observation |
| `w_avg_receiving_tds` | sum(receiving_tds) / n | touchdowns/observation |
| `w_avg_rushing_tds` | sum(rushing_tds) / n | touchdowns/observation |
| `w_avg_scrimmage_touchdowns` | sum(receiving_tds + rushing_tds) / n | touchdowns/observation |
| `w_catch_rate` | sum(receptions) / sum(targets) | fraction |
| `w_yards_per_target` | sum(receiving_yards) / sum(targets) | yards/target |
| `w_yards_per_reception` | sum(receiving_yards) / sum(receptions) | yards/reception |
| `w_yards_per_carry` | sum(rushing_yards) / sum(carries) | yards/carry |
| `w_yards_per_touch` | sum(scrimmage_yards) / sum(touches) | yards/touch |

Efficiencies are ratios of sums, never averages of per-game ratios. A zero
denominator returns None even with nonzero lateral production. An observed zero
numerator with positive denominator returns 0.0. Totals use integer arithmetic;
means and ratios are unrounded Python floats. No intermediate rounding occurs.
Signed yardage and legitimate lateral yards/TDs without targets/receptions remain
valid. Catch rate is a fraction, not a percentage. Source-permitted values above
one are retained without clipping and must not be interpreted as probabilities.
No receptions/targets or TD/touch ordering constraint is added.

## Worked example

Three eligible observations in chronological order:

| Game | Targets | Receptions | Receiving yards | Receiving TDs | Carries | Rushing yards | Rushing TDs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2 | 1 | 10 | 1 | 1 | 5 | 0 |
| 2 | 4 | 3 | 30 | 0 | 2 | 6 | 1 |
| 3 | 0 | 0 | 7 | 1 | 1 | -2 | 0 |

All three windows have count 3. Their eleven averages, in the table's order, are:
`2, 4/3, 4/3, 10/3, 8/3, 47/3, 3, 56/3, 2/3, 1/3, 1`.
The five efficiencies are `2/3, 47/6, 47/4, 9/4, 7`.
Catch rate uses `4/6`, not the average of the defined per-game rates `1/2` and
`3/4`. Game 3's lateral yards and touchdown contribute to production despite
zero targets and receptions. The focused tests check all sixteen results.

## Integration and limitations

Point-in-time correctness depends on truthful availability timestamps and
correctly selected historical statistic versions supplied by the caller. If a
supplied later correction was unavailable at cutoff, that observation is excluded;
this calculator does not reconstruct an earlier version or infer its availability.
Synthetic validation establishes calculation correctness, not historical data
availability, canonical certification or real-world predictive performance.

Production integration requires certified canonical statistics and verified
player/game/team identities. Identity remediation, canonical publication and
historical snapshot reconstruction remain separate unresolved dependencies.
PA-02 does not access their operational resources. Future PA-03 consistency
features and predictive models may consume these context-specific summaries;
no consistency metric, predictive training or team-model change is implemented.

Focused checks using the PlayerAnalytics clone's dedicated `.venv`:

    python -m pytest -q tests/features/player_pregame_rolling
    python -m pytest -q tests/features/player_game_usage
    python -m ruff check src/nfl_quant/features/player_pregame_rolling tests/features/player_pregame_rolling
    python -m ruff format --check src/nfl_quant/features/player_pregame_rolling tests/features/player_pregame_rolling
    git diff --check
