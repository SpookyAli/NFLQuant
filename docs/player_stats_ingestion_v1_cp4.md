# PP-02 CP4 — NFLverse weekly player-stat ingestion V1

Implemented L0 source truth only, using existing revision `7d93fa0524b1`.
No migration, canonical player identity mapping, player-game publisher, features,
model execution, markets, or predictions are added. CP3 tables remain unchanged.

## Source and pure contract

Installed nflreadpy 0.1.5 supports
`load_player_stats(seasons=[season], summary_level="week")`. Each normalized
requested season is fetched exactly once, independently. Seasons are sorted and
deduplicated, must be integer 1920–32767; no 2024–2026 restriction exists.
Batch size is a positive integer. CLI seasons are always explicit.

Required fields: player_id, season, season_type, week, game_id, team, targets,
receptions, receiving_yards, receiving_tds, carries, rushing_yards, rushing_tds.
Required text columns must have String dtype (an all-NULL player_id column may
have Null dtype); required integer columns must have integer dtype. No float,
numeric-string, Boolean, truncation, or null-stat coercion is performed.
Record validation enforces SQL SMALLINT/INTEGER bounds, positive week, partition
agreement, nonblank identifiers, nonnegative counts, and signed yardage.
Audited snapshots contain approximately 150 columns; the 13 required projections
are not a complete source-schema baseline. All additional columns are accepted,
retained, hashed, and reported neutrally in the result/CLI and at INFO level.
No complete baseline is established, so additional fields are not classified as
unexpected schema drift. Such classification would require an explicit baseline
comparison. Required-field/type incompatibilities still fail validation.
A nonempty response is required; missing required
columns, invalid records, and duplicate `(game_id, player_id)` identities fail the
whole request. NULL player IDs participate in duplicate detection and are preserved.

Anonymous rows remain unassigned; no invented IDs or discarded records. Lateral
receiving yards/TDs with zero targets/receptions are valid. Weekly 2PT semantics
are left unchanged; no PBP reconciliation adjustment is applied.

`raw_payload` preserves the complete normalized source record, including unknown
fields. NumPy scalars normalize to corresponding Python types; supported dates,
times, Decimals and nested JSON follow existing normalize_json_value/canonical_json
conventions. Non-finite numerics, including nested/unknown fields, are rejected.
Hash input is exactly `{"source_partition_season": season, "raw_payload": payload}`
using existing build_source_record_hash. No generated run ID, database ID, or
observation/ingestion clock enters this envelope. Required projections must match
the full payload/hash; the repository revalidates before insert.

## Immutable versions and observation membership

The repository uses bound PostgreSQL multi-row inserts, physically capped at
1,000 rows to bound bind counts, and ON CONFLICT DO NOTHING on the CP3 unique
version key. A separate lookup recovers inserted/existing IDs. There is no RAW
UPDATE/DELETE or updating upsert. Existing first_observed_at, ingestion_run_id,
payload, hash, and ingested_at stay unchanged.

Every observed record gets membership `(ingestion_run_id, raw_player_stats_id)`
with the actual aware UTC retrieval clock. Duplicate membership is non-mutating.
A → B → A across three runs creates two versions and three memberships, the third
referencing A's original ID. Original RAW run provenance identifies initial insertion;
membership identifies every subsequent observation.

The repository requires an active transaction and verifies that the ingestion run
belongs to the given source, is running, and has dataset_name player_stats_weekly.
The orchestration uses existing ensure_nflverse_source/create_ingestion_run and
status helpers; metadata updates are the only updating paths introduced indirectly.

## Transaction and concurrency boundary

Create/commit source registry and a running meta.ingestion_run first. Then one
transaction holds **all requested seasons'** data writes and the success status.
Acquire transaction-scoped advisory locks `(736241904, season)` in ascending
season order, before any fetch. These locks serialize cooperating observers and
prevent a later fetch from permanently winning the first-observation timestamp.
Lock scope intentionally includes source network loading. Keep operational
requests small; do not run an overlapping ingestion in parallel.

Fetch one season, capture UTC observed_at immediately after retrieval, validate
the entire snapshot, persist versions/memberships, then process the next season.
Only after all seasons succeed is the run marked succeeded in that transaction.
Any source, schema, record, persistence, or status failure rolls back **all** RAW
and membership writes for the request. A separate transaction marks the already
created run failed with zero committed new versions, not partial or succeeded.
No silently skipped or partially committed seasons exist in this implementation.
If connectivity prevents failure-metadata recording, an unfinished running run
must be investigated; it is never evidence of a successful snapshot.

Existing engine default PostgreSQL READ COMMITTED is used. Uniqueness additionally
arbitrates other writers; a second statement sees committed insert winners.
Serialization/database errors propagate from the application for whole-run retry;
there is no automatic retry. Direct repository callers must own the transaction
and acquire the same partition locks before observing source data.

## Counters and operational safety

Result: ingestion_run_id, source_id, normalized seasons, records_extracted,
new_versions_inserted, existing_versions_reused, observations_inserted, and
additional_source_fields per season. On success extracted = new + reused.
meta.records_extracted counts fetched rows; meta.records_inserted counts **new RAW
versions only**, not membership rows. Shared helpers set updated/rejected to zero;
rejected records fail the request, never become skipped successes. Detailed reused,
membership counters and additional-field lists are returned/printed, not new meta columns.

Observation clocks describe when NFLQuant retrieved each version, not game time or
original source availability. Historical 2024 records fetched in 2026 do not prove
pre-kickoff 2024 availability. No backdating or prospective qualification occurs.
The ingestion API records failure class, not arbitrary exception messages, in meta.
CLI errors are sanitized and exit 1; bad arguments exit 2; success exits 0 and
disposes the configured engine. Credentials are not printed.

## CLI and controlled ingestion preparation (not executed in CP4)

From the repository with .venv active and existing database configuration:

```powershell
python scripts/ingestion/ingest_nflverse_player_stats.py --seasons 2024 --batch-size 1000
```

With explicit operator approval only, verify the intended database and applied
Alembic revision separately, then ingest 2024, 2025, 2026 individually and repeat
each identical request. Do not automatically apply migrations. Previous audit
counts 18,983 / 19,422 / 6,488 are historical references, not assertions. Current
2026 data may include more games; source corrections can change any season.
Record extracted/new/reused/membership counts and additional fields at each attempt.
No live ingestion was performed while implementing this checkpoint.

Use bound :run_id/:season/:source_id values in existing approved read-only SQL
tooling; these are validation queries, not a new script or an instruction to write:

```sql
SELECT ingestion_run_id, source_id, dataset_name, status, parameters,
       started_at, finished_at, records_extracted, records_inserted, error_message
FROM meta.ingestion_run
WHERE ingestion_run_id = :run_id;

SELECT count(*) AS memberships, count(DISTINCT o.raw_player_stats_id) AS versions,
       min(o.observed_at), max(o.observed_at)
FROM raw.nflverse_player_stats_weekly_observation o
WHERE o.ingestion_run_id = :run_id;

SELECT source_partition_season, count(*) AS semantic_versions,
       count(*) FILTER (WHERE source_player_id IS NULL) AS anonymous_versions,
       min(first_observed_at), max(first_observed_at)
FROM raw.nflverse_player_stats_weekly
WHERE source_id = :source_id AND source_partition_season = :season
GROUP BY source_partition_season;

SELECT source_id, source_partition_season, source_record_hash, count(*)
FROM raw.nflverse_player_stats_weekly
GROUP BY source_id, source_partition_season, source_record_hash HAVING count(*) > 1;

SELECT o.raw_player_stats_id, o.observed_at, r.source_game_id, r.source_player_id
FROM raw.nflverse_player_stats_weekly_observation o
JOIN raw.nflverse_player_stats_weekly r USING (raw_player_stats_id)
WHERE o.ingestion_run_id = :run_id ORDER BY o.raw_player_stats_id;

SELECT r.raw_player_stats_id
FROM raw.nflverse_player_stats_weekly r
JOIN meta.ingestion_run initial ON initial.ingestion_run_id = r.ingestion_run_id
WHERE r.source_id <> initial.source_id;

SELECT o.ingestion_run_id, o.raw_player_stats_id
FROM raw.nflverse_player_stats_weekly_observation o
JOIN raw.nflverse_player_stats_weekly r USING (raw_player_stats_id)
JOIN meta.ingestion_run observed ON observed.ingestion_run_id = o.ingestion_run_id
WHERE r.source_id <> observed.source_id;
```

Compare membership count with that successful run's extracted count, not all-time
RAW version count. On unchanged reingestion: zero new versions, all versions reused,
and a full set of memberships for the **new** run. Capture each version's initial
first_observed_at/original run before reingestion and verify both remain identical
afterward; only the new membership clock changes. Expect uniqueness/provenance
queries to return no defects. Validate observed times against actual retrieval
logs, never historical kickoff. Verify no core/player-game publication occurred.

## Testing and remaining PP-03 work

Default tests mock NFLverse and transaction/unique-insert boundaries; no live DB
is required. They cover full-payload/hash validation, additional fields, grain errors, NULLs,
laterals, A → B → A, original clocks, membership conflicts, provenance, counters,
rollback and CLI behavior. Fake uniqueness tests are not a claim of live concurrent
PostgreSQL testing. No established disposable PostgreSQL test target was found;
no production/shared/unknown database was used. Validate controlled ingestion
against an approved target before operational adoption.

A nonempty valid frame cannot itself prove upstream completeness beyond schema,
grain and partition checks; reconcile fresh audit counts/coverage operationally.
PP-03 still owns canonical identity reconciliation, anonymous-row policy,
player-game publishing, and statistical reconciliation. No predictive/PIT feature
readiness or canonical statistical truth is claimed here.
