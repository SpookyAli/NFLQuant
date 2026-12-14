# PA-03 — Player Production Consistency V1

Pure descriptive variability over the same historical observations as
[PA-02](player_pregame_rolling_v1.md). Feature version:
`player_production_consistency_v1`. This is not a calibrated prediction interval,
probability distribution or future hit probability. No predictive model, betting
line analysis, database, publication or MEM-02 workflow is invoked.

## Input and shared selection

Call `calculate_player_production_consistency(history, contexts)` from
`nfl_quant.features.player_production_consistency.calculator` with the same
iterables of mappings accepted by PA-02.

History requires `game_id`, `player_id`, `team_id`, all seven existing statistics
(`targets`, `receptions`, `receiving_yards`, `receiving_tds`, `carries`,
`rushing_yards`, `rushing_tds`), `season`, `season_phase`, `kickoff_at`,
`completed_at` and `available_at`. Contexts require the three supplied identities,
`season`, `season_phase`, target `kickoff_at` and `information_cutoff_at`.

PA-02's `selection.select_player_pregame_windows` is the single implementation of
history preparation, context validation, eligibility and window selection used by
both calculators. It returns ordered contexts with the actual selected normalized
PA-01 observation rows. PA-01 continues to own source validation, canonical
duplicate grain and derived opportunities, touches, scrimmage yards and touchdowns.
Neither calculator duplicates that arithmetic.

Validation and semantics remain the [PA-02 contract](player_pregame_rolling_v1.md):

- Positive signed-BIGINT identities; integral seasons [1920, 32767]; canonical
  `regular`, `preseason` or `postseason` phase names.
- Strict integral source values (including supported NumPy integers), rejecting
  booleans, floats, strings, None and out-of-domain values. Counts are nonnegative
  signed-32-bit; yardage is signed-32-bit. No missing value becomes zero.
- Aware datetimes normalized to UTC. History requires
  `kickoff_at < completed_at <= available_at`; context cutoff must be no later
  than target kickoff. Missing or malformed clocks are rejected, never inferred.
- Eligibility requires matching player and season, both phases regular, different
  game IDs, historical kickoff strictly before target kickoff, and completion
  and supplied-version availability both strictly before information cutoff.
  Completion or availability exactly at cutoff is excluded.
- Same-season history from previous teams remains eligible. Missing rows imply
  neither participation, inactivity, injury nor zero production.
- History is unique at `(game_id, player_id)`; contexts are unique at
  `(game_id, player_id, information_cutoff_at)`. Metadata cannot disambiguate
  duplicates; equal UTC cutoff instants collide. Multiple distinct cutoffs for
  the same player-game remain separate outputs.
- History orders by `(kickoff_at, game_id)`, with game ID breaking timestamp ties.
  Outputs order by `(target_kickoff_at, game_id, player_id, information_cutoff_at)`.
  All rows are validated, even if ineligible or contexts are empty. Invalid input
  raises `ValueError`. Inputs, including nested metadata, are never mutated.

`WINDOW_SIZES` is reused directly: L3 and L5 take the latest three and five
eligible observations; season takes all eligible same-season regular observations.
Windows may be partial. Observed zero-production rows count, and absent games
are never fabricated. The integration test records actual selected rows through
both calculators and verifies their identities and contents, not just counts.
PA-02's public API, version, 60-field schema and numerical results are preserved.

## Output schema

Fresh dictionaries contain exactly 375 unique fields:

- Nine metadata fields: `game_id`, `player_id`, `team_id`, `season`, `season_phase`,
  `target_kickoff_at`, `information_cutoff_at`, `feature_version`,
  `source_feature_version` (the accepted `player_game_usage_v1` contract).
- Three observed-game counts: `l3_games`, `l5_games`, `season_games`.
- 363 analytical fields, the Cartesian product of three windows, eleven
  consistency metrics and eleven statistical variables below.

Names are `{window}_{metric}_{statistic}`, for example
`l3_stddev_receiving_yards`, `l5_median_targets`,
`season_zero_rate_rushing_tds` and `season_cv_opportunities`.
`definitions.FEATURE_FIELDS` defines the complete ordered schema.
PA-02 rolling averages and efficiency ratios are not included.

Statistical variables reuse PA-02's `AVERAGE_METRICS` directly: `targets`,
`receptions`, `carries`, `opportunities`, `touches`, `receiving_yards`,
`rushing_yards`, `scrimmage_yards`, `receiving_tds`, `rushing_tds` and
`scrimmage_touchdowns`. Zero rates and CV are dimensionless; variance uses squared
source units; other metrics retain the variable's units.

## Statistical conventions

For a nonempty selected series x with n observations, arithmetic mean mu and
median m:

| Metric | Formula / convention |
| --- | --- |
| `median` | Middle sorted value, or mean of the two middle values |
| `min` | Smallest observed value |
| `max` | Largest observed value |
| `variance` | Population variance: sum((x - mu)^2) / n |
| `stddev` | sqrt(population variance) |
| `q1` | Linear interpolated quantile at p = 0.25 |
| `q3` | Linear interpolated quantile at p = 0.75 |
| `iqr` | q3 - q1 |
| `mad` | median(abs(x - m)), unscaled |
| `zero_rate` | count(x == 0) / n |
| `cv` | population stddev / mu, only if all x >= 0 and mu > 0 |

For quantiles, sort values and use `h = (n - 1) * p`. Interpolate between floor(h)
and ceil(h) using the fractional part of h. Integer positions select that value.
This convention also applies to partial windows; no exclusive-quartile convention
or requirement for four observations is introduced. MAD has no scaling factor.
Standard-library `statistics` and `math` implement the calculations; no third-party
dependency is added. Integer observations remain exact through source arithmetic;
statistical outputs may be integers or unrounded Python floats. There is no
intermediate rounding, clipping, winsorization, smoothing or imputation.

Signed yardage and legitimate lateral production are preserved. Any negative
observation makes CV None, even if the mean is positive; zero or negative means
also make CV None. All other applicable metrics still include signed values.
PA-01's source-permitted receptions above targets remain accepted without clipping.

Empty windows have count zero and all 121 analytical values per window None.
For one observation, median/min/max/Q1/Q3 equal the observation, variance/stddev/
IQR/MAD equal zero, and zero rate is zero or one. CV is zero for a positive
observation and None otherwise. An all-zero series has zero rate one and CV None.
Zero variance from a single observation is not evidence of future consistency.

## Worked examples

For chronological targets `[0, 2, 4, 6]`, L3 selects `[2, 4, 6]`; L5 and season
select all four. For L5/season the eleven metrics in schema order are:

    median=3, min=0, max=6, variance=5, stddev=sqrt(5),
    q1=1.5, q3=4.5, iqr=3, mad=2, zero_rate=0.25, cv=sqrt(5)/3

For L3, median is 4, population variance is 8/3, Q1 is 3, Q3 is 5, MAD is 2,
zero rate is 0 and CV is sqrt(8/3)/4.

For receiving yards `[-1, 3]`, median is 1, variance is 4 and stddev is 2,
but CV is None because one observation is negative. Lateral production with
positive receiving yards and zero targets/receptions remains an observation;
no extra participation or statistical ordering constraints are imposed.

## Limitations and future integration

Small and partial samples yield unstable descriptive summaries. These features
measure historical variability, not uncertainty calibration or future outcomes.
Production use requires certified player statistics, verified identities, truthful
historical availability timestamps and correctly selected statistic versions.
The caller supplies one coherent version per player-game. If a later correction
is unavailable at cutoff, its observation is excluded; an earlier version is not
reconstructed or substituted. The calculator cannot certify those input facts.
Synthetic correctness tests do not establish historical availability or predictive
performance. Future models may consume these summaries with the observed counts;
no model training, probabilities, betting analysis or PA-04 is implemented here.

Focused validation from the dedicated PlayerAnalytics `.venv`:

    python -m pytest -q tests/features/player_production_consistency
    python -m pytest -q tests/features/player_game_usage tests/features/player_pregame_rolling
    python -m ruff check src/nfl_quant/features/player_pregame_rolling src/nfl_quant/features/player_production_consistency tests/features/player_production_consistency
    python -m ruff format --check src/nfl_quant/features/player_pregame_rolling src/nfl_quant/features/player_production_consistency tests/features/player_production_consistency
    git diff --check
