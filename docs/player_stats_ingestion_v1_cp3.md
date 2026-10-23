# PP-02 CP3 — RAW weekly player statistics migration V1

Revision `7d93fa0524b1` follows `6c82e9a413f0` as the sole Alembic head.
It creates only `raw.nflverse_player_stats_weekly` and
`raw.nflverse_player_stats_weekly_observation`; downgrade drops membership first,
then versions. No shared schemas or existing tables are altered or dropped.
Downgrade destroys these new tables' data; use only with explicit operational
approval and backups. No migration was applied during implementation.

L0 source truth only: all seven audited statistics are required integers, with
negative receiving/rushing yards allowed. Nullable source_player_id preserves
anonymous source records. Lateral yards/TDs without receptions remain valid.
Seasons use SMALLINT, agree with their partition, and are >=1920 (canonical
football season floor); week is positive with no hard-coded modern season list
or upper week cap. Season type is preserved as nonblank source text, not
restricted to an enum that could silently discard new source categories.
Required game/team IDs and optional non-null player IDs must be nonblank.

The version key is `(source_id, source_partition_season, source_record_hash)`;
all provenance FKs reference existing meta.source/meta.ingestion_run. SHA-256 is
lowercase hex. Future ingestion must use the existing canonical JSON/hash helper
over the **complete normalized semantic source record plus partition season**,
excluding run IDs and ingestion/observation clocks. Store the entire source record
as a JSONB object in raw_payload, including unknown additional columns. The DB
cannot prove payload completeness or recompute the Python canonical hash contract;
the later source adapter must enforce that projection/payload/hash agreement.

Semantic versions are append-only by ingestion contract, with no update path
introduced here. This migration does not install triggers or revoke privileged
SQL writes. Corrected content inserts a new hash; repeated content reuses its ID
and never refreshes first_observed_at or the initial ingestion_run_id.
first_observed_at and observed_at are explicit aware observation clocks;
ingested_at uses the canonical TIMESTAMPTZ/CURRENT_TIMESTAMP insertion default.

Observation uniqueness is `(ingestion_run_id, raw_player_stats_id)`. A → B → A
uses two semantic rows and three membership rows across three snapshot runs.
Record membership for every observed version, including reused versions, in
each later ingestion transaction. Run IDs must come from the matching source's
ingestion run; simple provenance FKs follow existing NFLQuant conventions and
do not independently enforce cross-table source/run ownership.

Observation clocks cannot retroactively prove historical source availability.
A historical backfill observed today is not a historical prospective snapshot.
No player mapping, extraction, canonical publishing, features, models, markets,
or ingestion adapter is part of CP3.

Indexes cover season/week, external game, external player, and initial run.
Membership's unique index covers run lookup; `(raw_player_stats_id, observed_at)`
supports version observation history without an extra run-prefix index.

Tests compile PostgreSQL upgrade/downgrade SQL offline and inspect SQLAlchemy
column/constraint/index objects. They verify ancestry, nullable identity, signed
yardage, absence of lateral restrictions, and no mutation of existing objects.
No established disposable PostgreSQL test mechanism was found; no production,
shared, or unknown database is used for destructive migration testing. These
checks do not claim live PostgreSQL enforcement validation.
