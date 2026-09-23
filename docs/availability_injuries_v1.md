# Availability / Injuries V1

This milestone adds reusable canonical player availability and nine team-game
counts. It does not change QB Context, Game Matrix V1/V2, or Spread models.
No model experiment is implemented.

## Source audit and schema contract

The source audit used nflreadpy 0.1.5 and actual individual-season Parquet frames.
`load_injuries([season])` returns a Polars DataFrame. Multiple-season loading uses
relaxed concatenation and can hide absent columns; ingestion never uses that mode.
Adapters require exact ordered columns and dtypes, including rejecting new columns.

Legacy ordered fields: season, game_type, team, week, gsis_id, position, full_name,
first_name, last_name, report_primary_injury, report_secondary_injury, report_status,
practice_primary_injury, practice_secondary_injury, practice_status, date_modified.

| Source era | Numeric types | Temporal/phase fields |
|---|---|---|
| 2018-2020 | season/week Float64, integral values required | date_modified Datetime(us, UTC); no season_type |
| 2021-2024 | season/week Int32 | date_modified Datetime(us, UTC); no season_type |
| 2025+ | season/week Int32 | season_type inserted immediately after season; no date_modified |

All other source columns are String. Modern season_type must agree with game_type:
REG for REG, POST for WC/DIV/CON/SB. Unknown phase/status domains fail rather than
silently map. The supported source period starts in 2018. Current audited rows all
have GSIS IDs; missing or malformed IDs fail, with no name fallback.

| Season | Raw rows audited | Expected target slices | Target slices with source |
|---|---:|---:|---:|
| 2018 | 5133 | 534 | 533 |
| 2019 | 5392 | 534 | 534 |
| 2020 | 5661 | 538 | 537 |
| 2021 | 5587 | 570 | 570 |
| 2022 | 5682 | 568 | 565 |
| 2023 | 5599 | 570 | 555 |
| 2024 | 6215 | 570 | 569 |
| 2025 | 6068 | 570 | 570 |
| 2026 | 433 | Not a historical target | 64 source slices, weeks 1-2 |

These are audit observations, never constants in publication logic or live-data
assertions in unit tests. 2023 stops after Wild Card. BUF/CIN 2022 week 17 source
rows have no matching canonical target in the audited population. In 2024 week 15,
Cade Stover (HOU) and Tyler Conklin (NYJ) each have Questionable -> Out revisions
with distinct modification timestamps. Legacy practice missingness is often the
literal whitespace string `"\n    "`; modern missingness uses null. The 2024 source
contains six report Notes, one practice Note, and twelve whitespace positions.

## RAW and ingestion

Migration 0014 (`d4f6a8b902c3`, parent `c9e3f5a701b2`) creates
`raw.nflverse_injury_report`, `features.player_game_availability`, and
`features.team_game_availability`. Earlier migrations are unchanged.

RAW preserves every source field above, nullable season_type/date_modified across
eras, source_partition_season, source_schema_era, source_record_hash,
first_observed_at, ingested_at, source_id and ingestion_run_id. Source/run IDs use
existing meta foreign keys. Original strings, including whitespace, are preserved.

Uniqueness is exactly `(source_partition_season, source_record_hash)`. The hash
includes the partition, era and every source semantic field, including
date_modified. Numeric season/week are integral; timestamps hash in UTC. Ingestion
clocks and run IDs do not participate. The candidate grouping key
`(season, game_type, week, team, gsis_id)` is deliberately not unique in RAW.

Each partition loads independently under a season ingestion advisory lock acquired
before fetching, so concurrent later observations cannot win the insertion race.
Observation time is captured immediately after the frame is fetched. All batches
and player mappings for that season commit
together. An identical rerun inserts zero rows and never changes first_observed_at,
ingested_at or the original run reference. A changed semantic version inserts a
new row. Earlier versions are retained. Meta run success/failure accounting follows
existing repository conventions; successful earlier seasons survive a later failure.

GSIS mapping uses the existing PlayerStore/resolve_player transaction lock, lookup,
creation and attachment rules. Unmapped valid GSIS IDs create canonical players
during ingestion. Publication only reads mappings and fails on missing/conflicting
identities, including two selected GSIS IDs mapping to the same canonical player.
Names and target-game participation never resolve identity.

## Temporal contract

Explicit bases are `source_modified`, `observed_at`, `week_aligned_backfill` and
`missing_source`.

### Legacy 2018-2024

Selection is **source-modification-time filtering over retained source records**:

1. Match season, game_type/round, week and canonical team alias valid at kickoff.
2. Group by GSIS ID and require date_modified strictly less than kickoff.
3. Select the greatest eligible timestamp. A later post-kickoff revision does not
   override an earlier eligible revision.
4. Conflicting versions at the latest eligible timestamp fail the season; no
   arbitrary tie-breaking. Identical source hashes identify the same version.
5. A player with only at/after-kickoff records contributes no selected player row.

This is not proof of a complete revision archive or first publication time. No
timestamp is inferred from week, kickoff, file metadata or ingestion time.

### Modern historical 2025+

No date_modified is available. `--modern-backfill-policy reject` is the default.
For each listed player, publication requires a source version first observed
strictly before kickoff. If none exists, the season fails before writes.

Explicit `--modern-backfill-policy week-aligned` publishes descriptive historical
rows, tagged `week_aligned_backfill` at both player and team levels. This mode is
non-strict PIT and sets source_max_time to null. Multiple different semantic
versions for one player in an untimestamped backfill slice fail rather than choose
by download order. This policy applies to the whole modern slice; it does not mix
backfill and observed_at rows silently.

### Prospective observation

For 2026+ prospective use (also valid for any defensibly observed modern season),
the default policy selects the greatest first_observed_at strictly before kickoff.
Conflicting latest observation ties fail. Post-kickoff versions cannot override
eligible pre-kickoff versions. A historical file downloaded after the game cannot
become PIT-safe merely because it now has an observation timestamp.

first_observed_at records the first observation of a semantic version, not every
subsequent appearance of that version. V1 does not reconstruct disappearance or
reappearance events, infer recovery from removal, or promise full report snapshots.

## Canonical player availability

Version: `player_availability_v1`. Key:
`(game_id, team_id, player_id, feature_version)`.

Rows include opponent, orientation, exact kickoff, GSIS ID, canonical_position,
report/practice injury descriptions and statuses, source_time_basis,
source_partition_season, source_modified_at, source_first_observed_at,
source_record_hash, source_fingerprint, created_at and updated_at. A composite FK
links each selected source version to RAW. Nullable source clocks remain separate.

Canonical strings are trimmed; whitespace-only values become null. Report statuses
are out, questionable, doubtful and note. Practice source strings map to
did_not_participate, limited, full and note. Unknown non-null values fail ingestion
or canonicalization. Note has no severity meaning. Raw strings remain in RAW.

## Team-game contract

Version: `team_game_availability_v1`. Exactly one row per requested canonical
`(game_id, team_id, feature_version)`, including source-missing slices. Target games
are final/scheduled games with a kickoff and two distinct canonical teams.

The exact nine predictive fields are:

| Field | Meaning among selected canonical player rows |
|---|---|
| listed_player_count | Number of distinct selected players |
| report_status_known_count | Recognized non-null report status, including note |
| report_out_count | report_status = out |
| report_doubtful_count | report_status = doubtful |
| report_questionable_count | report_status = questionable |
| practice_status_known_count | Recognized non-null practice status, including note |
| practice_dnp_count | practice_status = did_not_participate |
| practice_limited_count | practice_status = limited |
| practice_full_count | practice_status = full |

Diagnostics, not predictors: report_note_count, practice_note_count, source_rows,
selected_player_rows, source_feature_version, source_schema_era, source_max_time,
source_fingerprint and persistence clocks. source_rows counts all retained matching
raw versions, including ineligible revisions; selected_player_rows counts selections.
Fingerprints include source evidence and selected player fingerprints; clocks are
normalized to UTC for stable hashing. Ingestion/persistence clocks are not semantic
source identity, while first observation is retained as temporal provenance.

| Coverage | Basis | Nine predictive fields |
|---|---|---|
| present | source_modified, observed_at or week_aligned_backfill | Counts; categories may be zero |
| missing_source | missing_source | All NULL |
| no_eligible_pregame_rows | source_modified | All NULL |

Missing-source semantics apply even if an entire raw partition is absent: target
rows remain visible as unknown. Validation reports the resulting missing population;
successful structural validation is not a claim of adequate source coverage. Raw
absence never establishes health. Note diagnostics and selected-player diagnostics
are zero when no player was selected. source_max_time is the latest selected source
clock for source_modified/observed_at, otherwise null.

## Publication and independent validation

Publication uses REPEATABLE READ, a season advisory lock, and one transaction for
both feature tables. It removes stale player selections when policy/source changes
and retains all requested target slices. Null-safe upserts update only changed
rows, preserving created_at and no-op updated_at. A failed season rolls back both
tables; prior successful seasons remain committed.

The validator uses READ ONLY / REPEATABLE READ. It does not call the builder or
publisher. It independently matches slices and selects source candidates, then
checks population, keys, orientation, kickoff, GSIS identity, source versions,
canonical state, time basis, coverage, exact counts/nulls, Notes and fingerprints.
It reports per-season target/stored totals, coverage and basis distributions,
listed/known counts, per-predictor NULL counts, missing slices, identity coverage
and violations. Violations produce CLI exit code 1.

Validation JSON includes snapshots for no-op verification. Supplying `--baseline`
checks first-observation stability and unchanged canonical rows' created_at and
updated_at. Without a baseline, the report explicitly says idempotence was not
checked; one static snapshot cannot prove rerun behavior.

## Commands (PowerShell, repository root)

Use the repository virtual environment (Python 3.14). The commands below are for
review and later authorized operations. This implementation task does not run live
upgrade, ingestion or publication.

Offline migration review (no database connection):

```powershell
.venv\Scripts\python.exe -m alembic upgrade c9e3f5a701b2:d4f6a8b902c3 --sql
```

Real migration upgrade, only when separately authorized:

```powershell
.venv\Scripts\python.exe -m alembic upgrade d4f6a8b902c3
```

Historical ingestion:

```powershell
.venv\Scripts\python.exe scripts/ingestion/ingest_nflverse_injuries.py --seasons 2018 2019 2020 2021 2022 2023 2024 2025 --batch-size 1000
```

Strict source-clock cohort through 2024:

```powershell
.venv\Scripts\python.exe scripts/features/publish_team_game_availability.py --seasons 2018 2019 2020 2021 2022 2023 2024 --batch-size 1000
.venv\Scripts\python.exe scripts/features/validate_team_game_availability.py --seasons 2018 2019 2020 2021 2022 2023 2024
```

Explicit non-strict 2025 backfill:

```powershell
.venv\Scripts\python.exe scripts/features/publish_team_game_availability.py --seasons 2025 --batch-size 1000 --modern-backfill-policy week-aligned
.venv\Scripts\python.exe scripts/features/validate_team_game_availability.py --seasons 2025 --modern-backfill-policy week-aligned
```

Later no-op verification example (keep the same source and policy):

```powershell
.venv\Scripts\python.exe scripts/features/validate_team_game_availability.py --seasons 2024 | Out-File availability-before.json -Encoding utf8
.venv\Scripts\python.exe scripts/ingestion/ingest_nflverse_injuries.py --seasons 2024 --batch-size 1000
.venv\Scripts\python.exe scripts/features/publish_team_game_availability.py --seasons 2024 --batch-size 1000
.venv\Scripts\python.exe scripts/features/validate_team_game_availability.py --seasons 2024 --baseline availability-before.json
```

With unchanged upstream data, ingestion should insert zero and publication should
change zero. New source versions legitimately change provenance/selections and may
invalidate that expectation. Review source differences rather than erase history.

## Exclusions and future evaluation

Weekly rosters are excluded from V1 predictors. They may later support membership
and denominator work; all weekly roster rows are not the active 53-man roster.

There are no severity scores, healthy counts, availability percentages, position
groups/weights, injury-type weights or roster-normalized rates. No rest, travel,
venue, weather, market, EV, Kelly, Totals, Matrix V3, QB combination or player-props
model is added. The player table is canonical reusable data infrastructure only.

Future evaluation plan, not implemented here:

- PRIMARY: strict source-clock cohort through 2024, subject to the retained-record
  limitation above.
- SENSITIVITY: 2018-2025 including explicitly tagged 2025 week-aligned backfill.

Neither source completeness, confirmed participation, player health, complete
historical revision reconstruction nor predictive benefit is claimed by V1.

## Realized historical validation

The following records the completed live historical validation, separately from
the design and contracts above.

Migration:

- Revision: `d4f6a8b902c3`.
- Parent: `c9e3f5a701b2`.
- Applied successfully.
- Alembic current and head both: `d4f6a8b902c3`.

### Strict source-clock cohort: 2018-2024

Source ingestion:

- Total raw semantic records: 39,269.
- Full rerun extracted: 39,269.
- Full rerun inserted: 0.
- `first_observed_at` remained unchanged.

Publication:

- Canonical games: 1,942.
- Team-game rows: 3,884.
- Player-game rows: 39,226.
- Full rerun `rows_changed`: 0.
- Player/team `updated_at` remained unchanged.

Temporal validation:

- All selected player rows use `source_time_basis=source_modified`.
- 0 rows have `source_modified_at >= target kickoff`.
- Validator exit code: 0.

The temporal standard is **source-modification-time filtering over retained source records**.
These results do not imply that nflverse provides a complete historical revision archive.

Team coverage by season:

| Season | Team rows | present | missing_source | no_eligible_pregame_rows |
|---|---:|---:|---:|---:|
| 2018 | 534 | 533 | 1 | 0 |
| 2019 | 534 | 534 | 0 | 0 |
| 2020 | 538 | 536 | 1 | 1 |
| 2021 | 570 | 570 | 0 | 0 |
| 2022 | 568 | 565 | 3 | 0 |
| 2023 | 570 | 555 | 15 | 0 |
| 2024 | 570 | 569 | 1 | 0 |

Selected player rows by season:

| Season | Selected player rows |
|---|---:|
| 2018 | 5,131 |
| 2019 | 5,387 |
| 2020 | 5,648 |
| 2021 | 5,584 |
| 2022 | 5,665 |
| 2023 | 5,599 |
| 2024 | 6,212 |

2020 demonstrated the distinction between `missing_source` and
`no_eligible_pregame_rows`: one team-game slice had no matching source, and another
had source rows but no eligible pregame rows. Neither state was converted into
healthy zero-valued predictors; all nine predictive fields remained NULL.

For the known 2024 revision examples:

- Cade Stover week 15 selected the later eligible Out revision.
- Tyler Conklin week 15 selected the later eligible Out revision.

### Modern historical backfill: 2025

Source ingestion:

- Raw rows: 6,068.
- First rerun extracted: 6,068.
- Rerun inserted: 0.
- `first_observed_at` remained unchanged.

Default guardrail:

- Publication without an explicit modern backfill policy was rejected.
- Exit code: 1.
- The error stated that an explicit backfill policy is required.

Explicit week-aligned publication:

- `modern-backfill-policy=week-aligned`.
- Games: 285.
- Player-game rows: 6,068.
- Team-game rows: 570.
- First publication `rows_changed`: 6,638.
- Rerun `rows_changed`: 0.
- Player/team `updated_at` remained unchanged.
- Validator exit code: 0.

**2025 historical rows are NON-STRICT PIT and are tagged `week_aligned_backfill`.**
They are not `source_modified`, `observed_at`, or strict pre-kickoff data.

### Interpretation boundary

- **2018-2024:** source-modification-time filtering over retained source records.
- **2025 historical:** non-strict week-aligned backfill.
- **Future prospective modern observations:** may use `observed_at` only when the
  system actually first observes that semantic source version before kickoff.

The realized validation does not establish more temporal certainty than these
contracts provide.

- Game Matrix V1/V2 were not modified.
- Spread models were not modified.
- No Availability model ablation has been performed yet.
- No promotion decision exists yet.
