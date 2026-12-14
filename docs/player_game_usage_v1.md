# PA-01 — Player Game Usage & Production Metrics V1

A deterministic, pure descriptive calculator. It accepts supplied identities and
statistics; it performs no identity resolution, database access, ingestion,
publication, rolling calculation or prediction. Feature version:
player_game_usage_v1.

## Input contract

Call calculate_player_game_usage(rows) from
nfl_quant.features.player_game_usage.calculator with an iterable of mappings.

Each row requires supplied positive signed-BIGINT game_id, player_id and team_id,
and all seven existing PP-02/PP-03 statistic fields:

- targets, receptions, receiving_yards, receiving_tds
- carries, rushing_yards, rushing_tds

STAT_FIELDS aliases the existing ingestion STATS tuple. Validation reuses that
contract's integer helper: integral values (including supported NumPy integers)
normalize to Python int; booleans, floats, strings and None are rejected.
Counts are nonnegative signed-32-bit integers. Yardage is signed-32-bit.
No missing statistic becomes zero. Additional metadata is ignored and inputs,
including nested metadata, are never modified.

This is a projection of the existing player_game_stats_v1 domain, not a new
canonical statistics contract. See [PP-02 ingestion](player_stats_ingestion_v1_cp4.md)
and [PP-03 schema](player_game_stats_migration_v1_cp2.md).
The calculator does not verify that supplied identities exist in the database,
that team/game participation is correct, or that a row has been certified.

## Output, grain and duplicate handling

Returns fresh dictionaries sorted by (game_id, player_id). Each contains the three
identities, feature_version, the seven normalized source statistics, and the nine
metrics below. Empty input returns an empty list. Invalid input raises ValueError;
no partial result is returned.

The caller must select one canonical version per player-game from one coherent
publication/snapshot before calling. Repeated (game_id, player_id) is rejected,
including identical rows or differences in team, statistics, version or publication
metadata. Team ID is not a duplicate-key escape. No latest-version selection,
aggregation of duplicate rows or identity repair occurs here.

## Formulas and units

| Metric | Formula | Unit |
| --- | --- | --- |
| opportunities | targets + carries | opportunities |
| touches | receptions + carries | touches |
| scrimmage_yards | receiving_yards + rushing_yards | yards |
| scrimmage_touchdowns | receiving_tds + rushing_tds | touchdowns |
| catch_rate | receptions / targets | fraction |
| yards_per_target | receiving_yards / targets | yards/target |
| yards_per_reception | receiving_yards / receptions | yards/reception |
| yards_per_carry | rushing_yards / carries | yards/carry |
| yards_per_touch | scrimmage_yards / touches | yards/touch |

Totals remain Python integers; sums may exceed an individual SQL INTEGER field's
range. Ratios are unrounded Python floats. A zero denominator returns None even
when the numerator is nonzero; an observed zero numerator with positive denominator
returns 0.0. None denotes an undefined ratio, not missing source statistics.

Catch rate is a fraction, not a percentage: 0.75 means 75%. For ordinary rows
with receptions <= targets it lies between zero and one. The accepted source
contract deliberately does not require that ordering. A positive-denominator
source ratio greater than one remains unchanged: no clipping or new statistical
constraint is imposed, and the result must not be interpreted as a probability.

Signed yardage and legitimate lateral production are retained. Receiving yards
or receiving TDs with zero targets/receptions are valid; touchdowns are not
restricted by touch counts. The calculator does not assert participation,
routes, snaps, target share, player health, passing production or fantasy scoring.

## Worked example

Input:

    {
        "game_id": 100, "player_id": 8, "team_id": 2,
        "targets": 8, "receptions": 6,
        "receiving_yards": 75, "receiving_tds": 1,
        "carries": 4, "rushing_yards": 12, "rushing_tds": 1
    }

Derived metrics:

    {
        "opportunities": 12, "touches": 10,
        "scrimmage_yards": 87, "scrimmage_touchdowns": 2,
        "catch_rate": 0.75,
        "yards_per_target": 9.375,
        "yards_per_reception": 12.5,
        "yards_per_carry": 3.0,
        "yards_per_touch": 8.7
    }

## Validation and future integration

Synthetic tests exercise arithmetic, undefined denominators, signed and lateral
production, strict field domains, duplicate grain, ordering and input preservation.
They establish calculation correctness, not real-world predictive performance.

Future player rolling features can consume these per-game descriptive outputs
with explicit kickoff, availability and history-selection rules. These summaries
are not pregame predictors for their own game and carry no point-in-time guarantee.
No rolling features or model is implemented in PA-01.

Production use requires certified canonical statistics from a coherent selected
publication and verified player/game/team identities. Identity remediation and
canonical publication remain separate dependencies; this calculator does not
resolve or certify them. No MEM-02 code, resources or artifacts are involved.

Focused checks from this clone's virtual environment:

    python -m pytest -q tests/features/player_game_usage
    python -m ruff check src/nfl_quant/features/player_game_usage tests/features/player_game_usage
    python -m ruff format --check src/nfl_quant/features/player_game_usage tests/features/player_game_usage
