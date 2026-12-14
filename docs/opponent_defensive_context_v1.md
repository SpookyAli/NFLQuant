# PA-05 — Opponent Defensive Context V1

A pure calculator for collective defensive context and position-group production
allowed. These are separate descriptive dimensions, not individual matchup
projections, calibrated probabilities, defender assignments or opponent-adjusted
strength. Feature version: `opponent_defensive_context_v1`.

Call `calculate_opponent_defensive_context(game_history, collective_history,
positional_history, contexts)` from
`nfl_quant.features.opponent_defensive_context.calculator`. All inputs are iterables
of mappings; outputs are fresh dictionaries. No database, publication, historical
version reconstruction, position inference or MEM-02 resource is accessed.

## Historical game and prediction-context contracts

Each historical game requires `game_id`, `home_team_id`, `away_team_id`, `season`,
`season_phase`, `kickoff_at`, `completed_at`, `available_at`. Identities are positive
signed-BIGINT integers, participants must differ, and season is integral in
[1920, 32767]. Phase names reuse PA-02: `regular`, `preseason`, `postseason`.
Require `kickoff_at < completed_at <= available_at`. These rows assert completed
games; completion is never inferred from kickoff or current status. Game IDs
are unique, including across supplied versions. The caller supplies one coherent
selected metadata version per game.

Contexts require the seven PA-02 fields (`game_id`, `player_id`, `team_id`,
`season`, `season_phase`, `kickoff_at`, `information_cutoff_at`) plus
`opponent_team_id`, `position_group`, `position_available_at`. Player team and
opponent must differ; require `information_cutoff_at <= kickoff_at`.

Supported groups are exactly `WR`, `TE`, `RB`, `FB`, `QB`, `UNKNOWN`. Known groups
require an aware `position_available_at` strictly before information cutoff.
The field is also required for UNKNOWN, with value None. UNKNOWN preserves
collective context but always has zero positional coverage and undefined
positional metrics. Historical position classification is supplied, never inferred
from names, current rosters, raw position labels or future depth charts. The
existing depth-chart ingestion contracts preserve era-specific fields; they do
not establish this context's historical position assertion automatically.

Every timestamp must be an aware datetime representable in UTC; comparisons and
returned timestamps normalize to UTC. Naive or missing clocks are rejected.
The output grain is `(game_id, player_id, information_cutoff_at)`; duplicate contexts
are rejected even if team, opponent or position metadata differ, including equal
cutoff instants expressed in different timezones. Multiple distinct cutoffs are
supported. Outputs sort by `(target_kickoff_at, game_id, player_id, information_cutoff_at)`.

## Collective and positional sources

Both source types require `game_id`, `team_id` (defense), `opponent_team_id`
(opposing offense), `available_at`, `source` (nonblank identifier text, stripped
of surrounding whitespace), and `coverage_complete` (a genuine Python boolean
explicitly True). Additional metadata is ignored.

Every source must reference a supplied historical game and its two distinct
participants in the stated defensive/offensive orientation. Both home and away
defensive perspectives are valid. Source availability must be no earlier than
historical completion; it may precede metadata-version availability. Each source
and metadata version must independently be eligible at the requested cutoff.

Collective rows additionally require `feature_version="pbp_v1"` via the existing
`TEAM_GAME_PBP_FEATURE_VERSION`, signed finite `defense_epa_allowed_total`, and
these defensive counters:

- `defense_plays`, `defense_successes_allowed`, `defense_explosive_plays_allowed`.
- `defense_dropbacks_faced`, `defense_designed_rushes_faced`, `defense_drives_faced`.
- `neutral_dropbacks_faced`, `neutral_designed_rushes_faced`.

No unrelated offensive field or precomputed average is required. Counters are
strict nonnegative integers in [0, 2^63 - 1]. Successes, explosives, dropbacks,
designed rushes and drives individually cannot exceed plays. Each neutral count
cannot exceed its corresponding overall count. Positive plays require finite
EPA; zero plays require EPA None, preserving the existing PBP null convention.
EPA accepts finite real numeric values, excluding booleans, and normalizes to
Python float. Its source sign is preserved. Duplicate `(game_id, team_id)` rows
are rejected, including different source versions.

Positional rows additionally require `position_group` and the existing seven
PP-02/PP-03 fields: `targets`, `receptions`, `receiving_yards`, `receiving_tds`,
`carries`, `rushing_yards`, `rushing_tds`. Counts use [0, 2^63 - 1]; yardage uses
[-2^63, 2^63 - 1], reusing PA-04 aggregate bounds. Supported integral scalars,
including NumPy integers, normalize to Python integers. Booleans (including NumPy
booleans), floats, strings and None are rejected for integer fields. No additional
receptions/targets or TD/touch ordering constraint is imposed. Signed and lateral
production remain valid. Duplicate `(game_id, team_id, position_group)` rows are
rejected; different groups are independent sources. Explicit UNKNOWN-source
aggregates are accepted and validated as unclassified production, but UNKNOWN
contexts never consume positional rows. QB groups describe receiving/rushing
production only; no passing statistic is required or calculated.

The caller owns complete group coverage, historical classification, attribution,
anonymous/unclassified production treatment, source selection and truthful clocks.
A source identifier or coverage flag is not independent certification. Incomplete
supplied groups are rejected, not transformed into healthy zero production. No
partial canonical-player population is aggregated into positional totals.

## Validation, eligibility and windows

All game metadata, collective sources, positional sources and contexts are fully
validated in that order before output is returned. Invalid types, counts, EPA
nulls, attribution, completion/availability ordering, coverage assertions,
source versions and duplicates raise `ValueError`, even for unused or late rows
and empty context batches. Malformed late input can therefore prevent earlier
contexts from being returned; this is global input validation, not eligibility
or selective feature inclusion. Non-finite aggregate EPA also fails closed.
Valid late versions, including changed statistical values, never affect earlier
feature values or coverage. No older source version is retrieved as a fallback.

The underlying population is the opponent's supplied historical game schedule,
independent of the target player's observations and of statistical coverage.
For every context, eligible games must involve `opponent_team_id`, match target
season, have both phases regular, differ from the target game ID, and satisfy:

- historical kickoff < target kickoff;
- historical completion < information cutoff;
- historical metadata-version availability < information cutoff.

History sorts by `(kickoff_at, game_id)`. Reused PA-02 `WINDOW_SIZES` select the
latest three, latest five, or all eligible same-season regular-season games.
Partial windows are valid. Nonregular targets have empty windows.

Within each selected window, collective and positional sources join independently
by actual historical game and defensive team. Position-specific rows must also
match the context's known group. Each source contributes only if its version
availability is strictly before cutoff. Equal-cutoff sources are excluded.
Unavailable sources do not cause the selected window to extend to older games.
The player team's past schedule or observations do not restrict opponent history.

This deliberately differs from [existing team pregame PBP](team_game_pregame_pbp_features.md):
that module establishes kickoff-order safety, not historical revision availability;
its L3/L5 history can cross seasons and its season window can include postseason.
PA-05 adds explicit completion and version clocks and restricts all windows to
same-season regular games. Existing team features remain unchanged.

## All 21 metric formulas

Let C be independently eligible collective rows, P eligible matching positional
rows, and Gc/Gp their respective game counts. Every rate uses accumulated totals
over its own source population, not means of per-game rates.

| Collective metric | Formula over C |
| --- | --- |
| `defense_epa_allowed_per_play` | sum(non-null defense_epa_allowed_total) / sum(defense_plays) |
| `defense_success_rate_allowed` | sum(defense_successes_allowed) / sum(defense_plays) |
| `defense_explosive_rate_allowed` | sum(defense_explosive_plays_allowed) / sum(defense_plays) |
| `defense_dropback_rate_faced` | sum(defense_dropbacks_faced) / sum(defense_dropbacks_faced + defense_designed_rushes_faced) |
| `neutral_dropback_rate_faced` | sum(neutral_dropbacks_faced) / sum(neutral_dropbacks_faced + neutral_designed_rushes_faced) |
| `defense_plays_per_drive_allowed` | sum(defense_plays) / sum(defense_drives_faced) |
| `defense_plays_per_game` | sum(defense_plays) / Gc |
| `defense_drives_faced_per_game` | sum(defense_drives_faced) / Gc |
| `defense_dropbacks_faced_per_game` | sum(defense_dropbacks_faced) / Gc |
| `defense_designed_rushes_faced_per_game` | sum(defense_designed_rushes_faced) / Gc |

The first eight definitions are reused directly from the defensive subset of
existing team pregame PBP `RATIO_METRICS`; the final two follow their game-count
convention. No missing PBP total is reconstructed from a rate or proxy.

| Positional metric | Formula over P |
| --- | --- |
| `avg_targets_allowed` | sum(targets) / Gp |
| `avg_receptions_allowed` | sum(receptions) / Gp |
| `avg_receiving_yards_allowed` | sum(receiving_yards) / Gp |
| `avg_receiving_tds_allowed` | sum(receiving_tds) / Gp |
| `avg_carries_allowed` | sum(carries) / Gp |
| `avg_rushing_yards_allowed` | sum(rushing_yards) / Gp |
| `avg_rushing_tds_allowed` | sum(rushing_tds) / Gp |
| `catch_rate_allowed` | sum(receptions) / sum(targets) |
| `yards_allowed_per_target` | sum(receiving_yards) / sum(targets) |
| `yards_allowed_per_reception` | sum(receiving_yards) / sum(receptions) |
| `yards_allowed_per_carry` | sum(rushing_yards) / sum(carries) |

The four efficiency formulas reuse PA-01 numerator/denominator definitions.
Zero denominators return None. Integer totals remain exact until division; EPA
uses finite floating-point sums. Results are unrounded Python floats with normal
floating-point precision. No explicit rounding, clipping, smoothing or imputation
occurs. Signed yardage and catch rates above one remain unchanged and must not
be interpreted as probabilities.

## Coverage and full output schema

`definitions.FEATURE_FIELDS` explicitly specifies 84 unique fields:

- Twelve metadata fields: `game_id`, `player_id`, `team_id`, `opponent_team_id`,
  `season`, `season_phase`, `position_group`, `target_kickoff_at`,
  `information_cutoff_at`, `position_available_at`, `feature_version`,
  `source_feature_version`. The latter is `pbp_v1`, identifying collective PBP
  semantics; it does not certify a positional source or historical snapshot.
- Nine counts: `{window}_games`, `{window}_collective_games`,
  `{window}_positional_games` for `l3`, `l5`, `season`.
- Thirty collective fields: `{window}_{collective_metric}`.
- Thirty-three positional fields: `{window}_{positional_metric}`.

Underlying games and the two coverage populations are independent. An empty
statistical population has zero coverage and all of its metrics None. Complete
observed zero-production rows count: positional averages are 0.0 while undefined
efficiencies are None; collective zero-play rows retain EPA None and produce
0.0 for game-denominated counts. Missing rows never imply participation, activity,
health or zero production. Inputs and nested metadata remain unchanged.

## Worked synthetic example

Two collective rows have plays 10/30, EPA -2/8, successes 4/3, explosives 2/1,
dropbacks 6/10, designed rushes 4/20, neutral dropbacks 3/1, neutral rushes 1/9
and drives 2/3. Their ten aggregated outputs in table order are:

    6/40, 7/40, 3/40, 16/40, 4/14, 40/5, 20, 2.5, 8, 12

Two positional rows have targets 4/2, receptions 3/1, receiving yards 30/-4,
receiving TDs 1/0, carries 2/1, rushing yards 6/-2 and rushing TDs 0/1.
Their eleven outputs are:

    3, 2, 13, 0.5, 1.5, 2, 0.5, 4/6, 26/6, 26/4, 4/3

With one positional row unavailable, only that population and its count change;
collective context and underlying game selection remain intact. All counts and
formula results are covered by isolated synthetic tests.

## Production dependencies and limits

Collective defensive quality describes eligible team PBP production allowed.
Position-group allowed production describes the whole supplied group, not an
individual player's expected result. Neither is a matchup score, league ranking,
strength adjustment or predictive distribution. Individual projections require
separate future modeling and validation, outside PA-05.

Production integration requires verified game/team mappings, compatible complete
statistical sources, certified underlying player statistics where applicable,
historical positions, coherent selected versions and truthful availability.
The calculator cannot certify these caller assertions. Classification or source
version reconstruction, anonymous-production reconciliation and source adapters
remain external requirements. Synthetic tests establish calculation and contract
behavior, not historical availability or predictive performance. No PA-06,
external provider integration, team-model change or operational apply is included.

Focused checks from the clone's dedicated `.venv`:

    python -m pytest -q tests/features/opponent_defensive_context
    python -m pytest -q tests/features/player_game_usage tests/features/player_pregame_rolling tests/features/player_production_consistency tests/features/player_usage_share
    python -m pytest -q tests/features/team_game_pbp/test_team_game_pbp_calculator.py tests/features/team_game_pregame_pbp/test_pregame_calculator.py
    python -m ruff check src/nfl_quant/features/opponent_defensive_context tests/features/opponent_defensive_context
    python -m ruff format --check src/nfl_quant/features/opponent_defensive_context tests/features/opponent_defensive_context
    git diff --check
