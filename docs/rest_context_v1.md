# Rest Context V1

Feature version: `team_game_rest_context_v1`.
Table: `features.team_game_rest_context`.
Key: `(game_id, team_id, feature_version)`.

## Goal and source

Reusable canonical pregame rest context derives solely from `core.game` chronology.
It needs no external source, ingestion CLI or RAW layer. No scores, game results,
PBP, QB Context, Availability or market inputs participate in feature values.

This milestone does not evaluate predictive benefit. It adds no model, matrix,
ablation, final production refit or promotion decision.

## Target population and chronology

Each requested-season canonical game produces exactly two rows (home and away) if:

- season_phase is regular or postseason;
- game_status is final or scheduled;
- kickoff_at and both team IDs are present, and the teams are distinct.

Preseason, cancelled, postponed and in-progress games are not targets. Rows without
kickoff or valid distinct teams cannot enter the supported chronology. Non-null
chronology kickoffs must be timezone-aware. Duplicate canonical game IDs fail.

For each team, use only same-season regular/postseason chronology. Preseason is
excluded rather than used to manufacture a Week 1 rest value. Previous seasons are
excluded, so the offseason is never treated as rest. Postseason may follow a
regular-season game in the same NFL season.

Cancelled games are excluded from predecessor selection, targets and rolling
counts because they were not played. The latest strictly earlier non-cancelled
chronological candidate must be final. If it is scheduled, in_progress, postponed
or another non-final state, publication fails for that season instead of skipping
to an older final game. Consequently, publishing a future schedule containing
successive unplayed games can fail; V1 does not treat those games as completed.

Equal kickoff instants for two non-cancelled regular/postseason games involving the
same team in one season are an integrity failure. Duplicate chronology is not
resolved by game ID. No game-duration assumptions are introduced: actual physical
overlap cannot be inferred from kickoff timestamps alone. Source games for a row
must be strictly earlier than its target; target and future games never enter its
predecessor or count windows.

Output ordering is target kickoff, game ID, then home before away. Input/database
row order does not affect values or fingerprints.

## Exact five predictive fields

| Predictor | Definition |
|---|---|
| rest_hours_since_previous_kickoff | Exact elapsed seconds between previous and target kickoff / 3600; NULL at cold start |
| short_rest_flag | NULL at cold start; otherwise rest hours < 156.0 |
| extended_rest_flag | NULL at cold start; otherwise rest hours > 180.0 |
| games_in_prior_14_days | Same-season regular/postseason final team games in [target - 14 days, target) |
| games_in_prior_21_days | Same-season regular/postseason final team games in [target - 21 days, target) |

The ordered `PREDICTORS` contract contains only these five fields. 156 hours is
6.5 days; exactly 156 is not short rest. 180 hours is 7.5 days; exactly 180 is not
extended rest. The inclusive 156-180 hour interval is implicitly standard rest;
there is no standard_rest_flag.

Window lower boundaries are inclusive and the target boundary is exclusive. Only
final games count. Cancelled, non-final, preseason and previous-season games never
contribute. A final predecessor older than 21 days can yield positive rest hours
and zero counts in both windows.

With no prior same-season regular/postseason non-cancelled game, previous_game_id,
previous_kickoff_at, rest hours and both flags are NULL; both rolling counts are
zero. A non-final predecessor produces an integrity failure, not a cold start.

**rest_hours_since_previous_kickoff is kickoff-to-kickoff elapsed time, not
physiological recovery time** or elapsed time since the previous game ended.
Timestamps are normalized to UTC before subtraction, including across offset/DST
changes. No geographic time-zone feature is created.

## Identity, provenance and temporal limits

The row also stores game/team/opponent IDs, orientation, season, target kickoff,
previous game ID/kickoff, feature version, source_fingerprint and persistence
clocks. These are identity/provenance, not additional predictors. Season is retained
so stale rows can be found even if canonical season metadata is corrected.

Rest Context V1 is event-time safe relative to the canonical game chronology,
but it does not reconstruct every historical schedule revision from the upstream
source. Current canonical event chronology determines previous games and counts.
No historical available_at/observed_at is invented, and full source-revision PIT
reconstruction is not claimed. Final status is used as played-game evidence; no
target result or score is used as a feature input.

## Semantic fingerprint

SHA-256 covers target game ID, season, kickoff, team/opponent/orientation, version,
selected previous game ID/kickoff, the five predictor values, and ordered game
IDs/kickoffs participating in each 14/21-day window. Equivalent aware timestamps
hash identically after UTC normalization.

created_at, updated_at, core.game updated_at and observation clocks are excluded.
Core publisher clock churn therefore cannot create a semantic change. A window
source identity/time change changes provenance even if the count stays the same.
An unrelated game, future game or older nonprevious game outside both windows does
not affect the target fingerprint.

## Migration and publication

Migration `0015_create_team_game_rest_context_v1.py` has revision `e5a7b9c013d4`
and parent `d4f6a8b902c3`. It creates only the feature table, with game/team FKs,
nullable previous-game FK, unique primary key and team/version/kickoff and
season/version indexes. Checks enforce distinct opponents, different previous and
target IDs, positive finite non-null rest hours, coherent cold-start nullability,
nonnegative/nested counts and frozen flag thresholds. Cross-game chronology is
validated in application code, not SQL cross-row constraints.

The publisher loads all requested-season core game states, including non-final
states needed for predecessor integrity checks. It uses REPEATABLE READ and a
season transaction/advisory lock. Null-safe upserts preserve created_at, and preserve
updated_at when all stored semantic fields are unchanged. No-op rows_changed is
zero. Source changes update only affected rows; stale rows for the requested
season/version are deleted when target population changes. Deletions contribute
to rows_changed. Empty target populations still run stale-row cleanup.

A failed season rolls back atomically; prior successful seasons may remain
committed. Neither publication nor validation modifies core.game.

## Independent validator

Validation uses READ ONLY / REPEATABLE READ and never calls the production builder.
It independently scans same-season history to reconstruct population, latest
predecessor and exact windows, then checks keys, versions, orientation, kickoff,
cold-start values, previous-game identity/time, strict chronology, hours, thresholds,
counts and source fingerprints. Shared helpers only define frozen serialization
and UTC normalization, not the selection algorithm.

Each season report includes target/team-row counts, cold starts, rows with a
predecessor, min/median/max rest hours, short/extended counts, 14/21-day count
distributions, temporal/fingerprint violations and the complete violation list.
The CLI exits 1 on violations and 0 on success.

Optional `--baseline` reads a prior validation JSON report to check created_at and
updated_at stability for unchanged source fingerprints. Without a baseline the
report explicitly says idempotence was not checked. A static run alone does not
prove no-op behavior. Source corrections or target-population changes may
legitimately change the row or remove it.

## Future live commands

Run from the repository root with its Python 3.14 environment. The implementation
task does not apply migration 0015 or publish live Rest Context.

Offline SQL review (no database connection):

```powershell
.venv\Scripts\python.exe -m alembic upgrade d4f6a8b902c3:e5a7b9c013d4 --sql
```

Migration, when authorized:

```powershell
.venv\Scripts\python.exe -m alembic upgrade e5a7b9c013d4
```

Historical publication:

```powershell
.venv\Scripts\python.exe scripts/features/publish_team_game_rest_context.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025 --batch-size 1000
```

Independent validation:

```powershell
.venv\Scripts\python.exe scripts/features/validate_team_game_rest_context.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025
```

Optional later no-op baseline check:

```powershell
.venv\Scripts\python.exe scripts/features/validate_team_game_rest_context.py --seasons 2024 | Out-File rest-before.json -Encoding utf8
.venv\Scripts\python.exe scripts/features/publish_team_game_rest_context.py --seasons 2024 --batch-size 1000
.venv\Scripts\python.exe scripts/features/validate_team_game_rest_context.py --seasons 2024 --baseline rest-before.json
```

## Scope exclusions

No changes to Matrix V1/V2, no Matrix V3, no QB or Availability changes/combinations,
no spread-model changes or Rest ablation. No venue, coordinates, travel, geographic
time-zone features, altitude, weather, markets, prices, EV, Kelly, Totals or Player
Props. No scores, results, win/loss, point differentials or PBP predictors.

This is canonical feature infrastructure only. No predictive conclusion or model
promotion decision belongs to this milestone.

## Realized live validation

The predefined design and contracts above are preserved. The following records
the subsequently observed live historical publication and validation results.

### Migration and historical publication

Migration:

- Revision: `e5a7b9c013d4`.
- Parent: `d4f6a8b902c3`.
- Migration applied successfully.
- Alembic current/head after migration: `e5a7b9c013d4`.

Requested seasons: 2018-2025.

First publication result:

- `target_games`: 2227.
- `team_rows`: 4454.
- `rows_changed`: 4454.

This is exactly two Rest Context rows per eligible canonical game.

### Independent validator

The initial validator completed with exit code 0.

Population by season:

| Season | target_games | expected_team_rows | team_rows | cold_start_rows | rows_with_previous_game |
|---|---:|---:|---:|---:|---:|
| 2018 | 267 | 534 | 534 | 32 | 502 |
| 2019 | 267 | 534 | 534 | 32 | 502 |
| 2020 | 269 | 538 | 538 | 32 | 506 |
| 2021 | 285 | 570 | 570 | 32 | 538 |
| 2022 | 284 | 568 | 568 | 32 | 536 |
| 2023 | 285 | 570 | 570 | 32 | 538 |
| 2024 | 285 | 570 | 570 | 32 | 538 |
| 2025 | 285 | 570 | 570 | 32 | 538 |

Observed rest diagnostics:

| Season | min_rest_hours | median_rest_hours | max_rest_hours | short_rest_count |
|---|---:|---:|---:|---:|
| 2018 | 88.16666666666667 | 168.0 | 368.25 | 69 |
| 2019 | 95.5 | 168.0 | 367.25 | 72 |
| 2020 | 95.5 | 168.0 | 400.6666666666667 | 83 |
| 2021 | 95.5 | 168.0 | 390.0 | 79 |
| 2022 | 95.5 | 168.0 | 367.25 | 93 |
| 2023 | 95.5 | 168.0 | 370.75 | 89 |
| 2024 | 92.5 | 168.0 | 342.9166666666667 | 90 |
| 2025 | 96.0 | 168.0 | 369.0 | 93 |

Extended-rest counts and prior-window distributions are not reported here because
they were not retained in the compact validation output.

For every season 2018-2025:

- `temporal_violations = 0`.
- `fingerprint_violations = 0`.
- `violations = []`.

### No-op publication

Second publication result:

- `target_games`: 2227.
- `team_rows`: 4454.
- `rows_changed`: 0.
- Exit code: 0.

This demonstrates semantic publication idempotence.

### Clock-stability validation

A validator baseline was captured before a subsequent no-op publication. The
validator was then rerun against that baseline.

For every season 2018-2025:

- `idempotence_baseline_checked = true`.
- `temporal_violations = 0`.
- `fingerprint_violations = 0`.
- Violations: 0.

Team rows in the baseline-check validation:

| Season | Team rows |
|---|---:|
| 2018 | 534 |
| 2019 | 534 |
| 2020 | 538 |
| 2021 | 570 |
| 2022 | 568 |
| 2023 | 570 |
| 2024 | 570 |
| 2025 | 570 |

Baseline-check validator exit code: 0. Unchanged semantic rows preserved persistence
clocks (`created_at` and `updated_at`) across the no-op publication.

### Historical interpretation and temporal boundary

32 cold-start team rows appear in every season, corresponding to the first
same-season regular/postseason appearance for each NFL team. Median
kickoff-to-kickoff rest is 168 hours in every season. This is descriptive validation
only and is not evidence of predictive benefit; these distributions support no
causal or performance claims.

Rest Context V1 is event-time safe relative to the current canonical `core.game`
chronology, but does not reconstruct every historical upstream schedule revision.
`rest_hours_since_previous_kickoff` is kickoff-to-kickoff elapsed time, not
physiological recovery time.

### Milestone conclusion

Rest Context V1 canonical infrastructure passed historical publication,
independent validation, semantic no-op idempotence, fingerprint validation,
temporal validation, and persistence-clock stability for 2018-2025.

This milestone does NOT evaluate predictive benefit and does NOT promote any model.
