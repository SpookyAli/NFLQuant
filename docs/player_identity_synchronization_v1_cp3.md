# PP-03 CP3.2 — Canonical player identity synchronization V1

Implementation only; **no operational identity synchronization was executed**.
The eight historical GSIS identities remain unapproved until a separate CP3.3
decision. No canonical player-game publishing, source extraction, RAW mutation,
game/team mutation, migration, or PP-03 CP4 work is included.

The local CP3.1 contract is the design reference. Its final policy question is
resolved for this implementation by the CP3.2 task's explicit per-GSIS approval
rule: valid authoritative NFLverse GSIS may be proposed for GSIS-only creation,
but no consent is inferred from running preflight or from historical audit IDs.

## Architecture and read-only discovery

`core.players.synchronization.preflight(engine, source_id=..., selections=...,
candidate_ids=None)` uses one REPEATABLE READ transaction with
SET TRANSACTION READ ONLY. Discovery constructs no PlayerStore, obtains no identity
advisory lock, and executes no business-data or metadata writes. It reads exact
RAW observation membership, never the union of historical semantic versions.

Each explicit season/run must resolve to a completed succeeded NFLverse run for
dataset player_stats_weekly, matching the source and parameter seasons. All
memberships of that run are checked against source/partition, recorded extracted
count, nonempty season slices, projected RAW fields/full payload/hash, and unique
player/game grain before the requested season slice is used. This validates stored
snapshot consistency, not independent completeness of the upstream NFLverse feed.
No latest-run fallback exists.

### RAW signed-zero compatibility (PP-03 CP3.2.1)

The supplied read-only audit of pinned runs 53/54/57 (2024/2025/2026, source 1)
reported 132 signed-zero discrepancies among 45,782 records, all involving racr,
with no unresolved hash or projection mismatches. These are observed counts,
not hard-coded acceptance thresholds. Operational preflight has not been rerun
as part of this implementation.

Verification first reconstructs every projection using adapt_player_stats and
requires all fields other than source_record_hash to match under the existing
contract. Exact hashes pass normally. Only on hash mismatch, a present racr
whose recovered value is floating-point positive zero permits a temporary copy
with exactly that field replaced by -0.0. The historical semantic hash of that
copy must exactly equal the original stored hash; otherwise verification fails.
Integer zero, missing racr, unrelated hash discrepancies and projection changes
do not qualify. Neither the payload dictionary nor the stored hash is mutated.

This establishes equivalence under the known signed-zero representation loss;
it does not recover original physical JSON bytes. Ingestion adapters and global
hash definitions remain unchanged. Future ingestion normalization requires a
separately versioned contract decision. Preflight JSON counts expose
signed_zero_compatibility_rows for selected rows, separately from integrity
failures, which remain blocking. Original stored hashes remain in fingerprinted
source evidence; the count is deterministic and introduces no clocks.

The preflight also reports unresolved game/team/period integrity diagnostics.
Exact external game IDs resolve through core.game_external_id; team IDs resolve
through core.team_external_id with validity checked at the canonical kickoff's
UTC date. Missing/ambiguous/expired team mapping, missing game/date, season/week/
phase discrepancy, or team not participating in the game blocks apply. It does
not fix those conditions or infer identity from team participation.

## Candidate and evidence rules

One candidate per `(gsis, source_player_id)` across all selected appearances.
GSIS validation is strict `^00-[0-9]{7}$`; malformed spelling is not repaired.
NULL identities are reported separately as anonymous, never onboarding candidates.
Zero statistics, defensive positions, names, trades or spelling changes neither
suppress valid GSIS nor establish identity. No fuzzy/name-based lookup exists.

Trusted crosswalks come only from the existing weekly and snapshot depth-chart
RAW tables, joined to completed succeeded depth_charts runs owned by the same
source. Partition parameters, normalized GSIS/ESPN projections and source hash
are verified against the existing depth-chart contract. Both eras' historical
versions are considered; contradictory canonical owners block, rather than picking
the newest/convenient crosswalk. No additional crosswalk provider is implemented.
Absent crosswalks do not establish that an ESPN-only duplicate does not exist.

Crosswalk consistency is checked in both directions regardless of canonical
mapping availability. Multiple GSIS IDs sharing one ESPN ID, or one GSIS linked
to multiple ESPN IDs, produce blocked identity_conflict candidates with explicit
crosswalk_conflicts and source provenance. Discovery includes trusted reverse
evidence from GSIS IDs outside the selected player-stat snapshots when they share
a candidate's ESPN identifier, across both depth-chart eras. Repeated consistent
observations of the same pair remain valid. ATTACH_EXISTING also blocks when the
proposed canonical target already owns a different GSIS alias. Identifier
exceptions require separate review; there is no automatic exception policy.

| State | Proposed action |
| --- | --- |
| already_mapped | NO_OP; preserve exact existing player_id |
| link_existing_verified | ATTACH_EXISTING to the unique trusted canonical owner |
| new_gsis_candidate | CREATE_GSIS_ONLY, pending individual review |
| identity_conflict | BLOCK; never merge or reassign |
| insufficient_evidence | BLOCK, including malformed trusted ESPN evidence |
| invalid_gsis | BLOCK for review |
| anonymous | NO_OP classification outside candidate onboarding |

A stable explicit `--gsis` subset may form a smaller approved candidate batch;
it gets its own fingerprint and approval. Complete selected snapshot evidence is
still pinned, and global source integrity diagnostics still block apply.
Reconciliation always reports remaining scope-wide unmapped rows, so applying
a smaller batch is never represented as full-scope identity completion.

## Plan JSON contract

Contract player_identity_sync_v1; resolver player_identity_sync_resolver_v1.
The exported plan contains source_id; sorted selections of season/ingestion_run_id;
optional candidate_filter; per-snapshot scope_counts; overall source/identified/
anonymous/already-mapped/unmapped counts; distinct unmapped valid GSIS count;
candidate-state counts; exact RAW IDs/hashes, observed clocks, source games,
affected-row counts; descriptive names/positions; trusted crosswalk provenance;
relevant canonical mappings/aliases; diagnostics and uncertainty; and pending
proposed actions. Arbitrary ingestion parameters and connection secrets are not
exported; only parameter seasons enter the plan.

`snapshot_fingerprint` hashes pinned source/crosswalk/game/team evidence.
This includes relevant reverse-crosswalk records; candidates expose these as
reverse_crosswalk evidence. Changes to this evidence invalidate pending approvals
even when the additional GSIS is outside the selected candidate set.
`plan_fingerprint` uses existing canonical JSON/source SHA-256 conventions over
the semantic plan excluding created_at and itself. Meaningful source provenance
clocks remain evidence; incidental plan creation time and local paths are not
identity. Repeated unchanged preflights compare deterministically. JSON output is
a local artifact, not a database record. Treat plans as auditable data, not secrets
storage or executable instructions.

## Approval manifest

Separate JSON is required, with exact keys and an individually enumerated decision
for every selected candidate, including NO_OP. Unknown IDs, duplicates, omitted
decisions, BLOCK/rejected actions, wrong targets, changed scope, tampering and
missing evidence/review reference fail before any database write. A false or
missing duplicate-risk acknowledgement blocks GSIS-only creation. The manifest
does not approve candidates added to a later snapshot.

Illustrative synthetic structure only — **not an operational approval**:

```json
{
  "contract_version": "player_identity_sync_approval_v1",
  "plan_fingerprint": "<exact fingerprint of separately reviewed plan>",
  "source_id": 1,
  "selections": [{"season": 2030, "ingestion_run_id": 9001}],
  "review_id": "ILLUSTRATION-ONLY-NOT-AN-APPROVAL",
  "decisions": [{
    "gsis_id": "00-9999999",
    "decision": "approve",
    "action": "CREATE_GSIS_ONLY",
    "player_id": null,
    "evidence_basis": "Illustrative explicit individual evidence review",
    "acknowledge_espn_duplicate_risk": true
  }]
}
```

ATTACH_EXISTING requires the exact positive canonical player_id in the plan;
NO_OP likewise carries the existing ID. Creation has no fabricated future ID.
Approval/plan hashes provide integrity references, **not digital signatures or
proof of operator identity**. File custody and human approval authorization remain
operational responsibilities. No real approval manifest is stored in this repo.

## Transactional apply and audit-backed idempotency

`apply_plan(engine, plan, approval)` validates approvals, opens a READ COMMITTED
transaction, then constructs the existing PlayerStore to obtain advisory lock
736241901 **before** re-reading pinned evidence or deciding writes. READ COMMITTED
is intentional: a worker waiting for the lock must see the preceding worker's
committed identity state rather than an earlier repeatable-read snapshot.
Cooperating existing ingesters use this same lock. Privileged writers that ignore
the contract are outside the locking guarantee.

Current plan/snapshot must equal approved preconditions. ATTACH_EXISTING requires
the target still exists and trusted evidence still selects it. CREATE_GSIS_ONLY
calls PlayerStore.create/attach in the same transaction, only for approved valid
GSIS. No new registry or ownership-write implementation exists; resolve_player is
not called because it would create automatically. NO_OP performs only lookups.
No ESPN mappings are invented or automatically attached by this workflow.

Post-write reads verify every exact outcome and preserve every prior relevant
canonical mapping/alias. One failure rolls back all approved actions, newly
created players, external-ID mappings and audit bookkeeping. There is no partial
successful subset, automatic retry, ownership UPDATE/DELETE, merge, or orphan
player on attach failure. Source evidence is checked again before commit.

A successful mutating batch records one meta.ingestion_run with dataset
player_identity_sync_v1 in the same transaction; it is not a player-stat source
snapshot. Parameters include seasons/selections, plan and approval fingerprints,
review reference, resulting GSIS→player ownership, created/link/attach counters,
and the post-apply relevant identity fingerprint. Shared creation/success helpers
are reused. records_extracted means affected source appearances; records_inserted
means new GSIS links (not canonical-player count). All-NO_OP apply makes no metadata
record. Failed transactions leave no fabricated succeeded/partial audit record;
CLI reports failure instead. Crash/ambiguous commit requires audit verification.

Replaying the **same** approved plan/manifest looks up its completed audit under
the lock and rechecks snapshot fingerprint, exact recorded ownership, relevant
aliases and existing players. Only that verified previous application returns
success with zero new players/links. An arbitrary new mapping, deleted target,
changed alias, source revision or new crosswalk is stale, even if it resembles
the proposal; refresh the plan and approval. A plan with no matching audit may
not silently adopt somebody else's newly-created mapping as its own prior effect.

The returned audit report includes pinned runs, plan/approval reference, audit run,
existing no-ops, attached-existing GSIS, new players/links, affected source rows,
conflicts (blocked=0 only on success), outcomes and read-only reconciliation counts
for the same snapshots. Failures are exceptions/nonzero, not successful reports
with silently ignored conflicts. Counts distinguish appearances from identities.
The report returns only after transaction exit/commit succeeds. Local JSON files
are **not atomically committed with PostgreSQL**; output-file failure explicitly
does not imply database rollback. Database and filesystem failures must be handled
separately.

## Operator-controlled CLI (not executed operationally here)

From D:\PycharmProjects\NFLQuant with .venv active and intended database verified:

```powershell
# Substitute approved source ID and exact successful season/run; no implicit latest.
$sourceId = 1
$selection = '2030:9001' # synthetic format example only
python scripts/core/sync_player_identities.py `
  --source-id $sourceId --selection $selection `
  --output outputs/player_identity/preflight.json
```

Repeat --selection for additional seasons. Optional --gsis accepts an explicitly
enumerated smaller candidate batch. Without --apply the command never writes
PostgreSQL, including operational metadata. Review the exported plan and create a
separate approval manifest by controlled human review. A proposed CREATE is not
an approval. No identity may be operationally created during CP3.2.

Only in separately approved CP3.3:

```powershell
python scripts/core/sync_player_identities.py `
  --source-id $sourceId --selection $selection `
  --apply --plan outputs/player_identity/preflight.json `
  --approval outputs/player_identity/reviewed_approval.json `
  --output outputs/player_identity/apply_report.json
```

CLI scope and any --gsis filter must exactly match the plan. No switches authorize
all pending candidates. Re-run read-only preflight with the same selections for
independent post-apply reconciliation, and replay the exact approval to verify
zero new records. Review prior mapped ownership, pending identities, anonymous
counts and game/team diagnostics; do not call a still-unmapped scope complete.
Success/preflight-with-findings returns 0; invalid approval/stale state/DB failure
returns 1, argument errors 2. Error output omits connection strings. Missing output
files after an apply are investigated via existing audit before retry.

With --output, the full JSON is saved only to the specified path and stdout gives
a concise summary: path, plan fingerprint, selected snapshots, source/anonymous/
candidate/blocked counts, and transaction outcome. Without --output, stdout
remains machine-readable full JSON. A failed local report write returns 1, marks
the output as not saved, and reports the already completed database outcome
without implying rollback or exposing exception details.

## Temporal limitations and downstream work

GSIS-only creation cannot rule out an unidentified existing ESPN-only player.
Creation requires explicit acknowledgement of that residual duplicate risk, and
does not authorize automatic merging later. The audited eight identities / seventeen
rows and fifty-one anonymous rows are historical references, never production
constants or approvals. Tests include those GSIS as synthetic fixtures only;
Jacob Kibodi's offensive production and defensive zero-stat rows have no identity
decision weight.

Mappings are not bitemporal. Creating a 2026 mapping can change current resolution
of a 2024 RAW snapshot; neither created_at nor observed_at proves pre-kickoff identity
availability. Future canonical publishing must pin resolver version, resolution
fingerprint and exact canonical IDs. CP3.3 still requires separate code review and
operator authorization for controlled synchronization. PP-03 CP4 remains unstarted.

## Validation boundaries

Focused tests use deterministic RAW/crosswalk fixtures and a SQL-boundary fake
executing the real PlayerStore methods. They cover eligibility, no-write/no-lock
preflight, anonymous/malformed IDs, both source eras, grouping, trusted aliases,
approval integrity, stale inputs, audit-backed repeats, prior ownership, and whole
batch rollback without orphans. These are **not proof of live PostgreSQL lock,
isolation, transaction, or durability behavior**. No approved disposable integration
database was provided, and no operational database was used. Full source/mapping
reads favor simple auditable behavior over a specialized reporting framework.

```powershell
python -m pytest -q tests/core/players/synchronization
python -m pytest -q
python -m ruff check .
python -m ruff format --check src/nfl_quant/core/players/synchronization scripts/core/sync_player_identities.py tests/core/players/synchronization
git diff --check
```
