# PA-04 — Player Opportunity & Usage Share V1

Two pure calculators use explicitly supplied complete team-game totals. They do
not discover totals, resolve identities, certify coverage or access a database.
Game shares are descriptive; historical rolling shares reuse the exact player
observation windows selected by [PA-02](player_pregame_rolling_v1.md) and
[PA-03](player_production_consistency_v1.md). MEM-02 remains suspended.

## Player and denominator inputs

Both APIs are in `nfl_quant.features.player_usage_share.calculator`:

- `calculate_player_game_usage_share(player_rows, team_totals)`
- `calculate_player_pregame_usage_share(history, contexts, team_totals)`

Player rows use [PA-01](player_game_usage_v1.md) identities, canonical
`(game_id, player_id)` grain, strict source domains and normalized arithmetic.
The accepted seven statistics remain `targets`, `receptions`, `receiving_yards`,
`receiving_tds`, `carries`, `rushing_yards` and `rushing_tds`; no competing
player-stat definition is introduced. Player counts are nonnegative signed-32-bit
integers and yardage is signed-32-bit. Receptions above targets and legitimate
lateral production remain accepted. Supplied derived player values are ignored
and recalculated by PA-01.

Each `team_totals` mapping must contain the following required projections
(additional metadata is ignored):

- `game_id`, `team_id`: positive signed-BIGINT identities in [1, 2^63 - 1].
- All seven identically named statistics. Team counts use [0, 2^63 - 1]; team
  yardage uses [-2^63, 2^63 - 1]. These wider bounds accommodate aggregated totals.
- `available_at`: an aware datetime for the supplied denominator version.
- `denominator_source`: nonblank source identifier text, normalized by stripping
  surrounding whitespace. This identifies the caller's source, not certification.
- `coverage_complete`: a genuine Python boolean explicitly equal to True.

Identities/statistics reuse the existing strict integer validator. Supported
integral scalars normalize to Python integers; booleans (including NumPy booleans),
floats, strings, None and out-of-domain values are rejected. Team additive values
use the same PA-01 formulas: opportunities = targets + carries; touches =
receptions + carries; scrimmage yards = receiving yards + rushing yards;
scrimmage touchdowns = receiving TDs + rushing TDs. Derived sums are Python
integers and may exceed a single supplied field's bounds.

All supplied denominator rows are validated, even if unused or no players/contexts
are supplied. Missing fields, incomplete coverage, invalid source identifiers,
malformed clocks and duplicates raise `ValueError`. Team timestamps normalize to
UTC; missing/naive/non-datetime or nonrepresentable UTC clocks are rejected.
Duplicate `(game_id, team_id)` rows are rejected, including identical rows or
differences in source, availability or version metadata. The caller selects one
coherent denominator version per team-game.

The source identifier and completeness flag are caller assertions. This calculator
cannot independently verify completeness, semantic compatibility, identities or
truthful historical availability. Missing/incomplete coverage never becomes a
healthy/complete zero-valued denominator. An incomplete supplied row is rejected;
an absent row is represented explicitly.

## Formulas and units

For one player and its matching team-game total:

| Metric | Numerator / denominator |
| --- | --- |
| `target_share` | player targets / team targets |
| `reception_share` | player receptions / team receptions |
| `carry_share` | player carries / team carries |
| `opportunity_share` | player opportunities / team opportunities |
| `touch_share` | player touches / team touches |
| `receiving_yard_share` | player receiving yards / team receiving yards |
| `rushing_yard_share` | player rushing yards / team rushing yards |
| `scrimmage_yard_share` | player scrimmage yards / team scrimmage yards |
| `receiving_td_share` | player receiving TDs / team receiving TDs |
| `rushing_td_share` | player rushing TDs / team rushing TDs |
| `scrimmage_td_share` | player scrimmage touchdowns / team scrimmage touchdowns |

All are dimensionless, unrounded ratios, not percentages. Count-based shares use
nonnegative values. A player count exceeding the corresponding complete team
count is rejected (including positive player counts against zero team counts).
No additional receptions/targets or TD/touch ordering constraint is imposed.
Zero denominators otherwise return None. Observed zero numerators with nonzero
denominators return 0.0.

The three yardage ratios use signed net production, so negative numerators,
negative denominators and results outside [0, 1] remain valid. Other players'
signed production can reduce a team net total. For example, player receiving
yards -4 divided by team yards -2 returns 2.0. Nothing is clipped, imputed or
rounded. These signed ratios must not be interpreted as participation probabilities.

## Game-level output

Game feature version: `player_game_usage_share_v1`. Fresh output dictionaries
sort by `(game_id, player_id)` and contain 20 fields, fully specified by
`definitions.GAME_FEATURE_FIELDS`:

- `game_id`, `player_id`, `team_id`, `feature_version`, `source_feature_version`.
- `denominator_present`, `denominator_available_at`, `denominator_source`,
  `denominator_coverage_complete`.
- The eleven share fields in the formula table.

`source_feature_version` is PA-01's `player_game_usage_v1`. The exact
`(game_id, team_id)` join uses the supplied player's team. A present complete row
sets `denominator_present=True`, exposes its UTC availability/source, and reports
`denominator_coverage_complete=True` as the supplied assertion. If absent, the
player output remains, presence is False, the other denominator metadata and all
shares are None. No other game's or team's denominator is substituted.

This API has no prediction cutoff or required game-completion timestamp. It does
not filter denominator versions by generation time or claim pregame eligibility.
These game-level summaries are not pregame features for their own game.

## Pregame selection, pairing and output

Pregame feature version: `player_pregame_usage_share_v1`. History and contexts
are exactly the PA-02 contracts, including aware kickoff/completion/version
availability clocks, season and phase. The existing public
`selection.select_player_pregame_windows` is called directly; player eligibility
and window selection are not duplicated. It validates all player inputs,
rejects duplicate history/contexts, normalizes UTC, and preserves strict temporal
boundaries, ordering and same-season team changes. Eligible player observations
match the player and season, have regular phases on both history and target, and
have a different game ID. Historical kickoff precedes target kickoff; historical
completion and player-version availability both strictly precede the context cutoff.

For each selected observation, look up its historical `(game_id, team_id)`, never
the target team's identity. A matched denominator's availability must be at or
after historical completion; contradictory metadata is rejected. Matched count
contradictions are also rejected, even if the denominator version is late.
To enter paired aggregation, availability must be strictly before that context's
`information_cutoff_at`. Equal-cutoff and later versions are unpaired. Team
availability may precede the selected player-stat version's availability; each
source must independently satisfy its own clock rules. No clock is inferred.

Each L3/L5/season window is selected before denominator pairing. Missing or late
denominators reduce paired coverage, not the underlying observation count. A
window is never extended with older games to replace missing denominators.

For each share, aggregate **sum(player statistic) / sum(team statistic)** over the
same paired observations. Unpaired player values contribute to neither sum.
Never average individual game shares. Legitimate zero-valued team observations
remain pairs. An accumulated denominator of zero returns None, including signed
yardage cancellation. Empty paired populations have all shares None.

The output grain remains `(game_id, player_id, information_cutoff_at)`, supporting
multiple distinct cutoffs. Fresh dictionaries preserve shared context ordering.
`definitions.PREGAME_FEATURE_FIELDS` specifies all 48 unique fields:

- Nine PA-02-compatible metadata fields: `game_id`, `player_id`, `team_id`,
  `season`, `season_phase`, `target_kickoff_at`, `information_cutoff_at`,
  `feature_version`, `source_feature_version` (PA-01).
- Six coverage fields: `{window}_games` and `{window}_paired_games` for
  `l3`, `l5`, `season`.
- Thirty-three analytical fields: `{window}_{share_name}` for every share above.

Underlying counts represent selected supplied player observations. Paired counts
represent observations with eligible asserted-complete totals. Neither count
certifies player health, activity, participation or source completeness. Empty
history gives zero underlying/paired counts and all analytical values None;
partial windows are valid. All supplied inputs and nested metadata remain unchanged.

## Worked examples

A player's 8 targets, 6 receptions, 75 receiving yards, 1 receiving TD, 4 carries,
12 rushing yards and 1 rushing TD against team totals 40, 30, 300, 3, 20, 100, 2
produce, in formula-table order:

    0.2, 0.2, 0.2, 0.2, 0.2, 0.25, 0.12, 87/400, 1/3, 1/2, 2/5

Two paired games with targets 2/4 and 9/36 produce rolling target share 11/40,
not the mean of 1/2 and 1/4. A third selected observation with 100 targets but no
denominator leaves the numerator 11 and denominator 40; counts become 3 underlying
and 2 paired. Team net yards +10 and -10 cancel, yielding an undefined aggregate
yardage ratio even if the paired player's total is nonzero.

## Production integration boundaries

Player target share is not a target/dropback ratio. Player carry share is not
designed-rush participation. Existing team-game PBP features expose dropbacks and
designed rushes with different event domains; they are not substitutes for team
targets or carries. These features do not estimate snap share or routes.

Complete team totals are not sums of whichever canonical player rows happen to
be available. PP-03 explicitly permits accepted anonymous source records, which
need not attach to canonical players. Partial canonical membership cannot certify
team coverage. This module neither totals that population nor silently substitutes
RAW/canonical PBP event counts.

A future denominator adapter must establish complete team-game totals compatible
with the seven-stat player contract, reconcile anonymous/lateral production,
validate historical game/team mapping, and supply coherent version selection and
truthful availability. RAW PBP, canonical play events and existing team PBP
summaries require separate semantic reconciliation before any such integration.
No adapter, new provider, ingestion, database or canonical publication is added.

Production use still requires certified player statistics, verified identities
and independently established denominator coverage. Caller-supplied completeness
flags are not certification. Historical snapshot/version reconstruction remains
outside this module: unavailable supplied versions are excluded without retrieving
older versions. Synthetic tests establish arithmetic and contract behavior, not
historical availability, predictive performance or calibrated probabilities.
No team-model change, predictive training, MEM-02 work or PA-05 is implemented.

Focused checks from the clone's dedicated `.venv`:

    python -m pytest -q tests/features/player_usage_share
    python -m pytest -q tests/features/player_game_usage tests/features/player_pregame_rolling tests/features/player_production_consistency
    python -m ruff check src/nfl_quant/features/player_usage_share tests/features/player_usage_share
    python -m ruff format --check src/nfl_quant/features/player_usage_share tests/features/player_usage_share
    git diff --check
