# PP-03 CP2 — Canonical player-game statistics schema V1

Schema only. Revision `8ea40b1635c2` extends verified head `7d93fa0524b1`.
Database migration status: **NOT APPLIED**. No data is selected, published,
backfilled, activated, or resolved. Existing migrations and RAW tables are unchanged.

## Relational design

| New core table | Grain and purpose |
| --- | --- |
| player_game_stats_version | Immutable-by-application canonical seven-stat version |
| player_game_stats_publication | Pinned source/season/run plus resolver/input manifest |
| player_game_stats_publication_member | Unique publication/game/player selection of canonical and RAW versions |
| player_game_stats_publication_issue | Unique publication/RAW-version/issue-code diagnostics |
| player_game_stats_active_publication | Explicitly approved pointer, one per source/season |

Canonical versions have identity BIGINT keys and existing game/player/team FKs.
Contract version is checked as player_game_stats_v1. Targets, receptions, receiving
TDs, carries, and rushing TDs are nonnegative integer counts. Yardage is signed.
No targets/receptions ordering, lateral TD restriction, positive-yardage/reception
dependency, 2PT adjustment, or PBP reconciliation is introduced.

Canonical content uniqueness is game/player/contract/fingerprint. The later
fingerprint algorithm includes contract, canonical game/player/team IDs and all
seven statistics; it excludes RAW IDs/hashes, ingestion/observation/publication
metadata, EPA, and other auxiliary fields. Only lowercase SHA-256 format is
enforced here; no algorithm is implemented. Thus auxiliary-only RAW revisions may
share the same canonical version while publication lineage still pins exact RAW.

Publication logical identity is source/season/source-run/contract/resolver-version/
resolution-fingerprint/input-fingerprint. Timestamps are not identity. Resolver
version must be nonblank; both fingerprints are lowercase SHA-256. Seasons use
the existing canonical floor 1920, not a hard-coded audit season list. All counts
are nonnegative. Current-time defaults use aware PostgreSQL TIMESTAMPTZ;
validated_at is nullable until validation.

## Composite provenance and indexes

Members and issues reference `(publication_id, source_ingestion_run_id)` on the
publication, and the existing RAW observation UNIQUE key
`(ingestion_run_id, raw_player_stats_id)`. A member cannot reference a different
pinned run or an unobserved RAW version. There is no duplicated observed_at;
the referenced membership supplies the unambiguous observation clock.

Members additionally reference `(player_game_stats_version_id, game_id, player_id,
team_id)` on canonical versions, preventing canonical identity mismatch.
Supporting unique keys exist explicitly on the new parent tables; existing
observation uniqueness is reused without alteration. No weaker independent FK
substitutes are used. Publication/game/player is the member primary key.

Indexes support version player/team lookup, publication source-run lookup,
member version lookup, member/issue observation FK lookup, and active-pointer
publication lookup. Primary/unique prefixes already cover game lookup, publication
membership, issue membership, and source/season publication lookup; no duplicate
indexes are created solely for those prefixes.

## Publication and activation states

Publication status is draft, validated, or rejected. A validated row must have
source_row_count = published_member_count + accepted_anonymous_count,
blocking_issue_count = 0, and non-null validated_at. These are row-local checks,
not proof of aggregate completeness.

The active pointer has required status checked equal to 'validated' (with that
constant as default) and FK `(publication_id, source_id, season, status)` to a
matching publication UNIQUE key. PostgreSQL therefore rejects draft/rejected or
wrong-source/season activation. Default FK NO ACTION also prevents changing an
active manifest's referenced status/scope into a nonmatching value. Pointer
selection remains explicit: no publication ID default, MAX-ID rule, insert,
automatic activation, or cascade exists. Prior publications remain retained.

Issue codes: ANONYMOUS_PLAYER, UNMAPPED_PLAYER, UNMAPPED_GAME, UNMAPPED_TEAM,
AMBIGUOUS_IDENTITY, GAME_TEAM_MISMATCH, SEASON_PHASE_MISMATCH,
DUPLICATE_CANONICAL_GRAIN, SOURCE_MEMBERSHIP_MISMATCH. Resolution states are
unresolved, accepted_anonymous, resolved. accepted_anonymous requires
ANONYMOUS_PLAYER and NULL source_player_id. The future workflow must verify
acceptance against the referenced RAW row, not just these diagnostic labels.
No resolution workflow is implemented. Other unresolved issues must block
validation/activation; a rejected manifest can retain diagnostics for audit.

## Identity preflight and enforcement boundary

Audit evidence (not constants): 45,782 rows across runs 53/54/57 for seasons
2024/2025/2026; 45,714 rows already mapped, eight distinct GSIS identities remain
unmapped affecting seventeen identified rows, and fifty-one anonymous source rows
remain preserved. All 676 audited games resolved; no missing team mapping or
player-team/game mismatch was detected. **No player identity records are created
in CP2.** Anonymous rows stay traceable issues, not synthetic canonical players.

The future publisher must transactionally verify:

- Source run is complete, succeeded, dataset player_stats_weekly, owned by the
  selected source, and its parameters cover exactly the pinned season snapshot.
- RAW row source/season and resolved game/player/team match the selected fact;
  source period/game/team integrity and canonical grain are valid.
- Actual member/accepted-anonymous counts equal manifest counters, every source
  row is accounted for, no blocking/unaccepted diagnostics remain, and fingerprints
  represent the complete chosen resolution/input.
- Entire-season validation is atomic or equivalently safely staged; failures do
  not change previously active truth. Activation is a separate explicit operation.

FKs do not prove dataset/status/parameter eligibility, source ownership of an
ingestion run, source-to-canonical resolution, statistic/payload equality, hash
correctness, or cross-table count equality. Anonymous accepted status does not
itself increment counters. Application immutability is deliberate: no UPDATE/
DELETE trigger or privileged-role change is installed. Final versions, manifests,
members and accepted issues must be historically retained by the later application;
the active pointer is intentionally mutable. A malicious or faulty privileged
writer can still alter history; this schema does not claim trigger-level immutability.

Observation/creation/validation timestamps do not prove historical pre-kickoff
source availability. A retrospective RAW backfill never becomes prospective merely
by canonical publication. No result-availability clocks or historical cutoffs are
invented.

## Validation and operator-controlled migration

Offline Alembic PostgreSQL SQL compilation and metadata tests inspect ancestry,
types, checks, unique keys, composite provenance, activation protection, and drop
scope/order. Offline tests do **not** prove live PostgreSQL enforcement. No
established approved disposable PostgreSQL target was found; no destructive or
operational database test was executed.

```powershell
python -m pytest -q tests/core/test_player_game_stats_migration.py
python -m pytest -q
python -m ruff check .
python -m ruff format --check migrations/versions/0024_create_canonical_player_game_stats_v1.py tests/core/test_player_game_stats_migration.py
python -m alembic heads
python -m alembic history
git diff --check
```

After PR review and explicit operator approval only, from the repository in .venv
with the intended database verified and backups in place:

```powershell
python -m alembic current
python -m alembic heads
python -m alembic upgrade 7d93fa0524b1:8ea40b1635c2 --sql
# Review SQL; verify current revision is 7d93fa0524b1, then explicitly apply:
python -m alembic upgrade 8ea40b1635c2
python -m alembic current
```

Upgrade creates versions, publication, member, issue, then active pointer in core.
Downgrade drops only these tables/indexes in reverse dependency order without
CASCADE or schema drops. **Downgrade is destructive if these tables contain data.**
It requires separate approval/backups; the explicit command is
`python -m alembic downgrade 7d93fa0524b1`. No activation happens in either direction.

PP-03 CP3–CP6 still own missing identity onboarding/preflight resolution, pure
canonical adaptation/fingerprinting, coherent snapshot publishing, diagnostic and
aggregate validation, explicit activation, and controlled operational validation
under their separately approved scopes. None is started by this checkpoint.
