# Team Game Pregame Context V1

## Purpose and contract

Reusable canonical infrastructure integrates already-published context into
`features.team_game_pregame_context`, version `team_game_pregame_context_v1`.
The composite primary key is `(game_id, team_id, feature_version)`.
The frozen `src/nfl_quant/features/team_game_pregame_context/definitions.py`
and its existing contract tests remain the authority.

For each requested season, canonical targets are `core.game` rows with status
`final` or `scheduled`, a non-NULL kickoff, two non-NULL distinct teams.
Each target requires exactly one Game Venue row and one row per team from each
of QB, Availability, Rest, and Team Travel. Integration produces exactly two rows,
ordered by UTC kickoff, game ID, then home before away. Missing or duplicate
sources and mismatched identity, orientation, season, kickoff, version, venue,
or Travel-to-Game-Venue lineage fail publication rather than dropping targets.
Upstream rows for non-target games are not integrated; stale integrated rows in
the requested season/version are removed during synchronization.

### Frozen sources

| Table in `features` | Required version |
| --- | --- |
| `team_game_qb_context` | `qb_starter_context_v1` |
| `team_game_availability` | `team_game_availability_v1` |
| `team_game_rest_context` | `team_game_rest_context_v1` |
| `team_game_travel_context` | `team_game_travel_context_v1` |
| `game_venue_context` | `game_venue_context_v1` |

### Exact ordered predictors

The following 23 predictors are copied directly, with no transformations,
imputations, interactions, additional flags, rates, or scores:

1. `qb1_changed_from_previous_game`
2. `qb1_prior_team_games`
3. `qb1_prior_season_games`
4. `qb1_consecutive_team_games`
5. `team_qb1_changes_season_prior`
6. `qb1_season_share_prior`
7. `listed_player_count`
8. `report_status_known_count`
9. `report_out_count`
10. `report_doubtful_count`
11. `report_questionable_count`
12. `practice_status_known_count`
13. `practice_dnp_count`
14. `practice_limited_count`
15. `practice_full_count`
16. `rest_hours_since_previous_kickoff`
17. `short_rest_flag`
18. `extended_rest_flag`
19. `games_in_prior_14_days`
20. `games_in_prior_21_days`
21. `distance_from_home_anchor_km`
22. `timezone_shift_from_home_anchor_hours`
23. `absolute_timezone_shift_from_home_anchor_hours`

Game Venue remains at game grain. Its `venue_elevation_m` and
`international_venue_flag` are not copied into the team predictor block or table.
Its version and fingerprint are companion provenance. Travel's `target_venue_id`
must equal Game Venue's `venue_id`, and its `game_venue_source_fingerprint` must
equal the companion row's `source_fingerprint`. Integration uses this published
canonical resolution, including upstream overrides, rather than guessing a venue
from raw schedule labels.

## NULL semantics and diagnostics

QB `resolved`, `missing`, and `ambiguous` states are all valid. Integration copies
`qb1_player_id`, `qb1_resolution_status`, and `qb1_candidate_count`. Resolved requires
one candidate and a player; missing requires zero candidates and no player;
ambiguous requires more than one candidate and no player. Unresolved identity
does not exclude the team. Nullable QB predictors remain NULL; the upstream
non-null team QB change count retains its value.

Availability `present` retains actual counts. Both `missing_source` and
`no_eligible_pregame_rows` retain the complete NULL predictor block; neither means
healthy zero-valued predictors. `availability_coverage_status` and
`availability_source_time_basis` copy the upstream diagnostics exactly, including
`week_aligned_backfill`.

Rest cold-start hours and flags remain NULL. Prior-14/prior-21 counts retain their
upstream values, including zeros already present upstream. No NULL-to-zero
conversion occurs. All three Travel predictors must be finite and non-NULL;
distance is nonnegative and absolute timezone shift equals the absolute signed
shift. `anchor_venue_id` and `target_venue_id` remain diagnostics.

The table follows the exact frozen `FIELDS` order: identity, five upstream
versions, diagnostics, 23 predictors, five upstream fingerprints, integrated
fingerprint. `created_at` and `updated_at` are additional persistence clocks.
Predictor SQL types and nullability mirror upstream contracts. Foreign keys
reference canonical games, teams, nullable QB players, and anchor/target venues.

## Temporal interpretation boundaries

- QB 2018-2024 is weekly-aligned historical reconstruction without exact source
  publication timestamps; retained revisions are not a historical revision
  archive. QB 2025+ uses the latest snapshot strictly before kickoff across retained
  snapshot partitions. `source_partition_season` is download provenance, not a
  target-season or calendar-year filter: a 2026 target may use a retained 2025
  snapshot. Legacy weekly sources remain aligned to target season/week/phase
  under the upstream QB contract. Canonical target season is validated separately.
  Ingestion observation time is not retroactively treated as historical availability.
  Canonical identity corrections and retained revisions can change reconstruction.
  Historical source-revision/vintage limitations remain unchanged.
- Availability 2018-2024 uses **source-modification-time filtering over retained
  source records**. This does not imply a complete historical revision archive.
  Availability 2025 historical `week_aligned_backfill` is **NON-STRICT PIT**.
  Prospective modern `observed_at` is valid only when the system actually first
  observes that semantic version before kickoff. Integration copies provenance;
  it does not relabel historical backfills as strict pre-kickoff observations.
- Rest uses the current canonical kickoff chronology and strictly prior games,
  retaining the upstream same-season cold-start rules. It does not reconstruct
  every historical schedule revision or invent historical observation clocks.
- Venue/Travel uses current canonical venue resolution, frozen reference data,
  team-season anchors, and published frozen corrections/overrides. This is not a
  historical archive of when venue knowledge or corrections became available.
  Upstream fingerprints retain that lineage; this layer introduces no new
  venue resolution or travel calculation.

Combining these sources does not grant stronger temporal certainty than any
individual source contract.

## Fingerprints and publication

The integrated SHA-256 uses the project's canonical JSON hash utility. It covers
all semantic `FIELDS` except `source_fingerprint` itself: identity, all five source
versions, diagnostics, exact predictors, and all five upstream fingerprints.
Aware kickoff timestamps normalize to UTC. Input order and persistence clocks
(`created_at`, `updated_at`, ingestion clocks) do not affect the hash.

Publication deduplicates and sorts requested seasons. Each season has its own
REPEATABLE READ transaction and advisory transaction lock. All six input reads
(canonical games plus five source tables) share the snapshot. Source queries
filter exact versions and join canonical games for season selection, including
QB/Availability tables without a physical season column.

Only the integrated table is written. Synchronization rejects duplicate desired
keys, deletes stale season/version rows, and upserts with `IS DISTINCT FROM`
comparisons. Unchanged rows preserve `updated_at`; changes preserve `created_at`.
The returned count is actual deleted/inserted/updated rows. Positive integer batch
sizes are required. Each upsert statement binds one row, keeping the parameter
count below PostgreSQL limits even for large requested batches. Failure rolls
back that season; previously committed seasons can remain committed.

## Independent validation

The validator uses READ ONLY and REPEATABLE READ, loads canonical targets and all
five sources plus stored rows, and independently reconstructs membership and field
copies. It does not call the builder or publisher. It checks exact cardinality,
identity, all versions, diagnostics, predictors (including NULLs), upstream
fingerprints, venue/lineage consistency, and independently recomputes the semantic
fingerprint with the common hash encoder.

The structured report includes requested seasons, target games, expected/stored
team rows, rows by season, QB resolution and Availability coverage/time-basis
distributions, each predictor's NULL count, violations, and maximum `updated_at`.
The CLI exits nonzero on violations and always disposes its engine.

## Commands for later manual use

From the repository root with the project environment configured:

```powershell
# Offline rendering only; no database connection.
python -m alembic upgrade 18c0e2f346a7:29d1f30457b8 --sql

# Live operations below are documented for later manual use, not run in this task.
python -m alembic upgrade 29d1f30457b8
python scripts/features/publish_team_game_pregame_context.py --seasons 2018 --batch-size 1000
python scripts/features/validate_team_game_pregame_context.py --seasons 2018
```

Migration `0019_create_team_game_pregame_context_v1.py` has revision
`29d1f30457b8`, parent `18c0e2f346a7`, and creates only the integrated table and
its season/version and team/version/kickoff indexes. It is self-contained.

This milestone contains no predictive experiment, predictive conclusion, or model
promotion. Game Matrix V1/V2 and model code remain unchanged. No live publication,
validation, migration application, or historical data modification is part of
this implementation task; no realized live results are asserted here.

## Realized Historical Validation

The following records the completed live historical validation separately from
the frozen implementation contract above.

### Migration

Migration `0019_create_team_game_pregame_context_v1.py` was applied successfully.

- Revision: `29d1f30457b8`.
- Parent: `18c0e2f346a7`.
- Alembic current: `29d1f30457b8`.
- Alembic head: `29d1f30457b8`.

The reviewed migration created only
`features.team_game_pregame_context`, its two indexes, and advanced the Alembic
revision. Existing feature tables and historical source rows were not modified by
the migration.

### Historical publication population

Validated seasons:

2018-2025

Canonical target games:

2,227

Expected integrated team-game rows:

4,454

Stored integrated team-game rows:

4,454

Rows by season:

| Season | Team-game rows |
| --- | ---: |
| 2018 | 534 |
| 2019 | 534 |
| 2020 | 538 |
| 2021 | 570 |
| 2022 | 568 |
| 2023 | 570 |
| 2024 | 570 |
| 2025 | 570 |

Initial publication was performed in two stages:

- 2018: 267 target games, 534 team rows, 534 rows changed.
- 2019-2025: 1,960 target games, 3,920 team rows, 3,920 rows changed.

The complete 2018-2025 rerun produced:

- target games: 2,227
- team rows: 4,454
- rows changed: 0

This establishes no-op publication behavior for the observed unchanged upstream
state.

### Independent validation

The independent validator reported:

- expected team rows: 4,454
- stored team rows: 4,454
- violation count: 0

No missing, extra, duplicate, identity-mismatched, version-mismatched,
kickoff-mismatched, venue-mismatched, lineage-mismatched, predictor-mismatched,
or fingerprint-mismatched integrated rows were reported.

### QB Context distribution

| Resolution | Rows |
| --- | ---: |
| resolved | 4,436 |
| missing | 18 |
| ambiguous | 0 |

The 18 unresolved rows remain valid semantic observations. Nullable QB predictors
were preserved rather than converted to zero.

### Availability distribution

| Coverage status | Rows |
| --- | ---: |
| present | 4,432 |
| missing_source | 21 |
| no_eligible_pregame_rows | 1 |

Availability source time basis:

| Source time basis | Rows |
| --- | ---: |
| source_modified | 3,863 |
| missing_source | 21 |
| week_aligned_backfill | 570 |

The 570 `week_aligned_backfill` rows correspond to the historical 2025
non-strict sensitivity-era source contract. Integration does not relabel them as
strict PIT.

All nine Availability predictors are NULL on the 22 rows whose coverage is
`missing_source` or `no_eligible_pregame_rows`.

### Rest Context missingness

Rest cold-start semantics were preserved:

- `rest_hours_since_previous_kickoff`: 256 NULL rows
- `short_rest_flag`: 256 NULL rows
- `extended_rest_flag`: 256 NULL rows

Both schedule-count predictors were complete:

- `games_in_prior_14_days`: 0 NULL rows
- `games_in_prior_21_days`: 0 NULL rows

Cold-start NULLs were not converted to zero.

### Travel Context completeness

All three Travel predictors were complete across all 4,454 rows:

- `distance_from_home_anchor_km`: 0 NULL rows
- `timezone_shift_from_home_anchor_hours`: 0 NULL rows
- `absolute_timezone_shift_from_home_anchor_hours`: 0 NULL rows

No Travel/Game Venue lineage violations were reported.

### Integrated predictor missingness

Observed QB predictor NULL counts:

- `qb1_changed_from_previous_game`: 285
- `qb1_prior_team_games`: 18
- `qb1_prior_season_games`: 18
- `qb1_consecutive_team_games`: 18
- `team_qb1_changes_season_prior`: 0
- `qb1_season_share_prior`: 274

These NULLs retain the upstream QB semantic meaning and are not treated as
publication failures.

### No-op verification

After the complete historical publication and successful validation, the exact
2018-2025 publication was repeated.

Result:

`Rows changed: 0`

The subsequent independent validation again reported:

`violation_count: 0`

The observed maximum persistence timestamp remained unchanged:

`2026-09-24 16:00:48.836545-06:00`

This confirms that, for this unchanged upstream snapshot, the integrated
null-safe upsert did not advance `updated_at` on a no-op rerun.

### Interpretation boundary

This validation establishes structural and semantic correctness of the integrated
Team Game Pregame Context V1 layer for the currently reconstructed 2018-2025
historical corpus.

It does not strengthen the temporal guarantees of any upstream source:

- QB historical source/revision limitations remain.
- Availability 2018-2024 remains source-modification-time filtering over retained
  records.
- Availability 2025 remains non-strict `week_aligned_backfill`.
- Rest remains based on current canonical game chronology.
- Venue/Travel remains based on current canonical venue resolution and frozen
  corrections.

No predictive experiment has been performed on the combined context block.

No Game Matrix version has been changed.

No spread model has been promoted or modified.