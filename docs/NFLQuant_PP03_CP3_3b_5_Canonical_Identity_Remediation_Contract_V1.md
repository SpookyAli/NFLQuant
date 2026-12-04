# NFLQuant — PP-03 CP3.3b.5: Canonical Identity Remediation Contract V1

**Document status:** Reconciled for CP3.3b.8A — subject to final operator review
**Implementation status:** Discovery/Planner V1 accepted; offline Approval V1 implemented; operator authentication and transactional apply not implemented
**Operational status:** Not authorized
**Contract identifier:** `player_identity_remediation_v1`
**Resolver identifier:** `player_identity_remediation_resolver_v1`
**Architecture:** Canonical Identity Management — L0 to L1 prerequisite
**Repository baseline:** main after merged PR #48; earlier checkpoint baselines retained below
**Baseline commit:** `62435ebf747eb0d7b0b64dcae7f287bc1c11ab40` (planner baseline: `9c2489758e5e804b6ea9a837a7f3ed4aa8e3d5a8`; original draft: `b0e96603cf0e8b8932310b7c654dc4e77bee9e90`)
**Database baseline:** Alembic `8ea40b1635c2`

---

## Reconciliation and checkpoint authority

This canonical Markdown copy preserves the original local draft's substantive
requirements and all 15 ID invariants. The original extensionless file remains
untouched in its original dirty worktree: 46,417 bytes, SHA-256
`8bf7283ee65a9a85273da3c1997ef19194fc0d35cd96d7749234c02ec52703d2`;
its staged version remains empty. It was read explicitly as UTF-8. This copy
normalizes line endings only. Neither this reconciliation nor successful offline
planning constitutes operational acceptance, approval or authority to apply.

The original design describes the complete eventual workflow. CP3.3b.8A adds
strict offline review sealing/validation only. Operator authentication,
transaction, concurrency, audit, replay and post-apply requirements remain
mandatory future obligations, not offline implementation claims. No partial
mutation service is introduced. CP3.3b.8B and CP3.3b.8C are not started.

Every substantive reconciliation decision is recorded below:

| Decision | Reconciliation |
| --- | --- |
| R01 Baseline/status | PR #47 was verified merged at `9c2489758e5e804b6ea9a837a7f3ed4aa8e3d5a8`; accepted discovery head `2215ee04f0ebba2e0f0f96f187541793a53e97fe` is an ancestor with identical tree content. Schema reference remains `8ea40b1635c2`; no migration is applied. Implementation uses a new isolated worktree. |
| R02 Draft custody | Original bytes, location, staged empty addition, other local work and existing stash remain preserved. This separate `.md` is the reconciled repository document and still requires final operator review. |
| R03 Stage separation | Accepted Discovery V1 performs protected read-only discovery. CP3.3b.7 consumes its compact report entirely offline; source reads, database connections, PlayerStore, locks, evidence retrieval, approvals and operational audit writes are outside the planner. |
| R04 Dependency policy | The earlier attachment allowance is tightened to the accepted conservative Discovery V1 policy: relevant nonidentity functional rows and alias dependencies block both attachment and split. Unknown/unsupported surfaces block; no dependent-fact migration is permitted. This narrows eligibility rather than weakening safety. |
| R05 Reachability | The migration-0024 version/member composite may be PROVEN_UNREACHABLE only under the accepted bounded zero-root proof with exact supporting references and complete recorded root scope. It is not global table emptiness or a general composite executor. Offline validation replays the recorded proof, not database reads. |
| R06 Evidence | Accepted projection/record-identity/full-record-fingerprint distinctions, exact correction direction, negative assertions, non-waivable investigation completeness and complete connected investigation remain mandatory. Two independent conclusions need distinct record identities and complete record fingerprints; checksums do not establish provider authenticity or factual independence. |
| R07 Fingerprints | The planner verifies the exact accepted discovery digest and independently available identity, dependency, reference and PBP matching digests. Full source/external inputs are absent; their fingerprints are inherited and bound, not independently recomputed. Global hashing and historical synchronization/discovery algorithms remain unchanged. The plan binds the compact discovery companion without its incidental creation clock. |
| R08 Historical status | Earlier section-19 dispositions are recovered investigation hypotheses only. Accepted CP3.3b.6.3 reports contain eight BLOCK candidates and 17 appearances, with zero proposed mutation delta. The original conditional recovery target in section 27 remains hypothetical, never a required count or authorization. Correct historical PBP attribution is 70 total / 41 event / 29 derived occurrences. |
| R09 Actions/CLI | Current proposal actions are NO_OP, ROUTE_TO_SYNCHRONIZATION, ATTACH_VERIFIED_GSIS, SPLIT_MISLINKED_IDENTITY and BLOCK. Discovery uses its existing CLI; the new offline CLI only accepts local discovery/output paths. The original combined apply CLI below is a future specification; no apply or approval flags exist in CP3.3b.7. |
| R10 Future apply | Shared writer lock `736241901`, READ COMMITTED visibility after acquisition, exact revalidation, dependency protection/maintenance window, narrow conditional ESPN transfer, full rollback, atomic successful audit, audit-backed replay, unaffected ownership and independent post-apply synchronization remain obligations. They require separately authorized disposable PostgreSQL transactional integration before apply. |
| R11 Resource findings | CRD-F012 (observed discovery peak 8,244.72 MiB) and CRD-F013 (408,647 inspected PBP versions against a 500,000 limit) remain open for profiling/pre-apply review. Offline planning does not repeat those scans or redesign source loading/hashing. |
| R12 Symbolic state/batches | New owners use deterministic candidate-bound symbolic references; no database surrogate IDs or creation clocks are fabricated. Existing aliases retain exact IDs and clocks; ESPN transfer is an owner-change proposal, not delete/reinsert. Conflicting proposals are all blocked. Any blocked candidate prevents complete mutation-batch eligibility; individual proposals are review data only. |
| R13 Batch preservation (CP3.3b.7.1 / F014) | Final validated operations define one batch-wide partition of all recorded aliases into unchanged ownership and exact ESPN transfers, with all existing recorded players preserved. Candidate preservation remains local, with a global-inventory reference and explicit previous transfer owner. No per-candidate global unaffected list may contradict an independent split. This clarifies the unpublished output schema; all new fields are fingerprinted. Future apply must also preserve ownership outside the recorded scope. |
| R14 Physical evidence (F015) | Artifact hash, media type and canonical record locator identify one immutable physical evidence record with one full-record fingerprint and compatible mandatory projection. Different artifact IDs cannot manufacture independence. Era/raw depth-chart ID identifies one retained crosswalk record. Conflicting representations are rejected even after correct rehashing. Original bytes, provider authenticity and factual independence are not inferred. Existing distinct-record/full-fingerprint requirements remain mandatory. |
| R15 Selected appearance grain (F016) | Retained selected appearances must be unique at season/run/game/pending-GSIS grain, in addition to existing observation-membership and immutable-version checks. Duplicate RAW IDs are not the only invalid duplication; structurally inconsistent appearances are rejected without adjusting counts or claiming complete RAW membership verification. Discovery producer schemas, behavior, hashes and synchronization semantics remain unchanged. |
| R16 Offline approval (CP3.3b.8A) | Explicitly authored complete review decisions bind the exact semantically validated merged plan, candidates, operations, evidence and batch preservation. Sealing only validates, orders decisions and adds the approval fingerprint; reviewed_at is supplied and semantic. Action-specific true acknowledgements cannot waive blockers. Reject/defer and non-mutating acknowledgements are valid review data without an executable subset. Complete-batch review eligibility is offline consistency, not authenticated approval, factual ownership or operational authorization. Section 13's earlier illustrative schema is explicitly superseded by the strict contract linked below; ID-08 and all future apply/audit/replay obligations remain mandatory. |

Exact implemented input/output schemas, diagnostics, validation, offline acceptance
and resource measurements are in [Planner V1](player_identity_remediation_planner_v1.md).
The exact offline review schema is in
[Approval V1](player_identity_remediation_approval_v1.md). Sections 14–18, 24 and
26 below remain future operational apply requirements. Section 13 is reconciled
with CP3.3b.8A below; integrity checks do not establish actual operator authority.

## 1. Objective

Implement a controlled, deterministic and auditable mechanism for correcting canonical player identity associations that cannot be resolved safely through the existing Canonical Player Identity Synchronization V1 workflow.

The remediation workflow must support:

- Identification of incorrectly associated cross-namespace identities.
- Attachment of independently verified GSIS identifiers to existing ESPN-only canonical players.
- Separation of distinct persons incorrectly represented by a single canonical player.
- Preservation of valid historical identities.
- Explicit evidence-based authorization.
- Transactional execution and post-remediation reconciliation.

The objective is to establish reliable canonical player identity resolution before implementing canonical player-game statistics publication.

This contract does not authorize operational identity mutations.

## 2. Architectural references

The implementation must remain consistent with:

- `docs/NFLQuant_PP03_CP3_1_Canonical_Player_Identity_Synchronization_Contract_V1.md`
- `docs/player_identity_synchronization_v1_cp3.md`
- `docs/player_stats_ingestion_v1_cp4.md`
- `src/nfl_quant/core/players/identity.py`
- `src/nfl_quant/core/players/synchronization/`
- Existing RAW weekly player-statistics and canonical player-game-statistics migrations.
- Existing source hashing and ingestion audit conventions.

The recovered PP-03 CP1 canonical player-game-statistics design is a downstream architectural reference. Its unpublished documentation must be reconciled separately against the implemented schema before becoming canonical repository documentation.

Where historical drafts disagree with the implemented and accepted canonical architecture, preserve the accepted architecture and explicitly report the discrepancy.

## 3. Scope

### 3.1. In scope

- Explicit pinned source-snapshot selection.
- Offline reviewed external evidence.
- Exact identifier ownership discovery.
- Cross-namespace conflict classification.
- Direct and relevant indirect dependency analysis.
- Deterministic remediation plans.
- Individual approval manifests.
- Controlled GSIS attachment.
- Controlled separation of mislinked identities.
- Transactional ownership correction.
- Durable audit evidence.
- Post-remediation reconciliation.
- Audit-backed idempotent replay.

### 3.2. Out of scope

- General-purpose player merging.
- Canonical player deletion.
- Historical GSIS deletion or reassignment.
- Arbitrary external-ID replacement.
- Automatic duplicate-player cleanup.
- Name-based or fuzzy identity resolution.
- RAW source mutation.
- Automatic external-data extraction.
- New source ingestion pipelines.
- Canonical player-game-statistics publication.
- Feature engineering and predictive modeling.
- Retroactive point-in-time identity availability claims.
- Operational execution against the production or development database without separate authorization.

### 3.3. Schema policy

V1 shall initially reuse:

- `core.player`
- `core.player_external_id`
- `meta.source`
- `meta.ingestion_run`

No migration is proposed by this contract.

If implementation reveals that durable auditability, ownership safety or dependency verification cannot be satisfied using the existing schema, implementation must stop and report the requirement for a separately approved schema extension.

## 4. Identity invariants

The following invariants are mandatory.

| ID | Invariant |
|---|---|
| ID-01 | One external identifier within a namespace resolves to at most one canonical player. |
| ID-02 | Canonical player IDs represent persons, not source records, names, positions or roster assignments. |
| ID-03 | Existing valid historical GSIS ownership must remain unchanged. |
| ID-04 | An anonymous source row must never create a canonical player. |
| ID-05 | Names alone must never authorize identity attachment or reassignment. |
| ID-06 | Different persons must never be merged merely because descriptive attributes overlap. |
| ID-07 | An existing canonical mapping must not be silently overwritten. |
| ID-08 | Every mutating remediation action requires explicit individual approval. |
| ID-09 | RAW source records, hashes and observation membership remain immutable. |
| ID-10 | Unexpected ownership changes must fail the complete transaction. |
| ID-11 | Remediation must never introduce orphan canonical players. |
| ID-12 | Historical identity evidence must remain recoverable after remediation. |
| ID-13 | Existing unaffected mappings must remain unchanged. |
| ID-14 | Remediation must not manufacture historical availability timestamps. |
| ID-15 | No candidate with unresolved contradictory evidence is eligible for apply. |

Existing legacy GSIS identifiers must be preserved exactly as stored. The valid-format rule for new NFLverse GSIS candidates does not authorize normalization, replacement or deletion of historical identifiers.

For identities touched by Remediation V1, the resulting active ownership must contain no more than one GSIS and one ESPN alias per canonical player. Existing unrelated namespace anomalies, if discovered, must be reported rather than automatically repaired.

## 5. Existing identity architecture

The existing canonical player entity is minimal:

```text
core.player
    player_id
    created_at
```

External identifiers are maintained separately:

```text
core.player_external_id
    player_external_id
    player_id
    namespace
    external_id
    created_at
```

The supported namespaces currently include:

- `gsis`
- `espn`

The unique external identity key is:

```text
(namespace, external_id)
```

The existing `PlayerStore` provides:

```text
lookup(namespace, external_id)
create()
attach(namespace, external_id, player_id)
```

The existing transaction-scoped advisory lock is:

```text
736241901
```

All remediation writes must participate in this same identity-writer locking protocol.

The remediation workflow must not call `resolve_player()` during discovery or for uncontrolled mutation, because the existing resolver may automatically create a canonical player when no mapping exists.

Generic reassignment, deletion and merging capabilities must not be added to the ordinary identity-resolution interface.

## 6. Evidence trust model

### 6.1. Evidence categories

| Category | Description | Permitted use |
|---|---|---|
| E1 | Verified pinned RAW player-statistics observation | Establish exact source GSIS and affected appearances |
| E2 | Verified RAW depth-chart crosswalk from eligible succeeded ingestion runs | Existing trusted crosswalk evidence |
| E3 | Pinned NFLverse Players dataset | External identifier and descriptive identity evidence |
| E4 | Authoritative identifier-bearing provider records | Independent ownership confirmation |
| E5 | Documented upstream correction or authoritative mapping statement | Explicit correction evidence |
| E6 | Names, positions, teams, college and career metadata | Corroboration and contradiction detection |
| E7 | Existing canonical database ownership | Current state and mutation preconditions |

E6 and E7 do not independently establish real-world identity ownership.

An existing database association may itself be the defect under investigation.

NFLverse Players is not assumed globally error-free or independently authoritative for every crosswalk.

### 6.2. Evidence sufficiency

#### GSIS attachment

An attachment requires:

1. An exact valid pending GSIS in an eligible pinned RAW snapshot.
2. Verified evidence identifying the same person in the destination ESPN identity.
3. An unambiguous existing canonical destination.
4. No conflicting active GSIS at the destination.
5. No unresolved contradictory crosswalk evidence.

An explicit trusted identifier pair or an independently documented authoritative crosswalk may satisfy the identity requirement.

Where direct crosswalk evidence is unavailable, a reviewed evidence package must establish the linkage through authoritative identifier-bearing records and sufficiently discriminating, consistent identity attributes. A name, team or position match alone is insufficient.

#### Identity separation

A split requires two independently established conclusions:

1. The historical GSIS and pending GSIS represent different persons.
2. The ESPN identifier currently linked to the historical GSIS belongs to the person represented by the pending GSIS.

The first conclusion does not imply the second.

If either conclusion remains uncertain, the candidate must remain blocked.

An upstream issue, correction proposal or community report is not by itself authorization to transfer ownership.

### 6.3. Evidence provenance

Every external evidence artifact must record:

- Evidence identifier and source classification.
- Provider and exact source locator.
- Retrieval timestamp in UTC.
- Local content SHA256.
- Applicable GSIS and ESPN identifiers.
- Exact selected source records or reproducible record locators.
- Relevant descriptive and identifier-bearing projections.
- Review reference.
- Known contradictions and limitations.

Evidence must be pinned and available locally before operational planning.

Preflight and apply must not retrieve live external records or silently replace a previously reviewed evidence snapshot.

A checksum verifies content integrity, not provider authenticity or factual correctness. Human review and evidence custody remain separate operational responsibilities.

### 6.4. Contradictory evidence

Contradictory evidence must be preserved and classified.

An authoritative correction may supersede an erroneous association only when its scope, source, affected identifiers and reasoning are explicitly documented in the evidence package.

Do not discard inconvenient observations, select a convenient latest record, or infer that an absent crosswalk proves no relationship exists.

## 7. Snapshot selection

Remediation must reuse the existing synchronization source-validation semantics.

The caller must explicitly supply:

```text
source_id
season
ingestion_run_id
```

One or more successful season/run selections may be included.

No implicit latest-run fallback is permitted.

The workflow must preserve:

- Exact RAW observation membership.
- Source and dataset ownership.
- Source-record hashes.
- Projected source values.
- Anonymous source rows.
- Existing signed-zero compatibility rules.
- Canonical game and team validation.
- Season, week and phase integrity.
- Duplicate source-grain detection.

The existing `racr` signed-zero compatibility mechanism must remain unchanged.

Unexpected hash mismatches, projection mismatches or source-integrity diagnostics block operational remediation.

A historical snapshot's valid internal membership does not establish complete season coverage or historical pregame availability.

## 8. Candidate grain and classification

The primary candidate grain is:

```text
(namespace = 'gsis', pending_gsis_id)
```

Multiple source appearances of the same GSIS form one identity candidate.

Each candidate must retain exact source appearances and relevant associated identifiers.

### 8.1. Candidate states

| State | Meaning |
|---|---|
| `already_resolved` | Required identity ownership is already valid |
| `route_to_synchronization` | Normal synchronization is the appropriate workflow |
| `verified_attachment_candidate` | Verified pending GSIS may attach to an existing canonical player |
| `verified_split_candidate` | Evidence supports a controlled identity separation |
| `identity_conflict` | Contradictory or incompatible ownership |
| `insufficient_evidence` | Evidence does not establish required identity conclusions |
| `dependency_conflict` | Existing dependencies prevent V1 remediation |
| `invalid_identifier` | Unsupported or malformed candidate identifier |
| `unsupported_remediation` | Required mutation exceeds the V1 action set |

Candidate states describe evidence and eligibility. They do not represent operator approval.

All actionable candidates remain pending until separately approved.

## 9. Supported remediation actions

### 9.1. `NO_OP`

Preserve an already verified identity.

No canonical identity or operational metadata writes are necessary for an all-NO_OP batch.

### 9.2. `ROUTE_TO_SYNCHRONIZATION`

Report that the candidate belongs to the existing Synchronization V1 workflow.

This is a non-mutating disposition, not a remediation write action.

Candidates requiring ordinary `CREATE_GSIS_ONLY` must be processed through the existing approved synchronization contract.

### 9.3. `ATTACH_VERIFIED_GSIS`

Attach one verified pending GSIS to an existing canonical player.

Required before-state:

```text
Existing canonical player P
    ESPN: E
    GSIS: absent

Pending GSIS G
    owner: absent
```

Required after-state:

```text
Existing canonical player P
    ESPN: E
    GSIS: G
```

Preconditions:

- Canonical player P exists.
- ESPN E belongs to P.
- GSIS G is valid and unassigned.
- P has no conflicting GSIS alias.
- Reviewed evidence establishes that G and E represent the same person.
- Dependency and contradiction checks pass.

Expected mutation:

```text
new_canonical_players = 0
new_gsis_links = 1
espn_transfers = 0
deleted_players = 0
```

The operation shall reuse the existing `PlayerStore.attach()` mechanism after successful authorization and revalidation.

### 9.4. `SPLIT_MISLINKED_IDENTITY`

Separate two distinct persons incorrectly represented by a single canonical identity.

Required before-state:

```text
Canonical player P_OLD
    GSIS: G_OLD
    ESPN: E

Pending GSIS G_NEW
    owner: absent
```

Required after-state:

```text
Canonical player P_OLD
    GSIS: G_OLD

New canonical player P_NEW
    GSIS: G_NEW
    ESPN: E
```

Preconditions:

- P_OLD exists.
- G_OLD belongs to P_OLD and represents a verified historical identity.
- E belongs to P_OLD.
- G_NEW is valid and unassigned.
- G_NEW and G_OLD represent distinct persons.
- Authoritative reviewed evidence establishes that E belongs to the person represented by G_NEW.
- P_OLD satisfies the V1 dependency policy.
- No incompatible aliases or unknown dependent consumers exist.
- The exact before-state matches the approved plan.

The destination canonical player ID must be allocated by the database during apply.

The plan must not fabricate or predict a future surrogate ID.

Expected mutation:

```text
new_canonical_players = 1
new_gsis_links = 1
espn_transfers = 1
historical_gsis_transfers = 0
deleted_players = 0
```

The narrowly scoped ESPN transfer may update the owner of the existing ESPN alias row while preserving its identifier and alias row primary key.

The update must match the exact alias row, namespace, external identifier and expected previous owner, and must affect exactly one row.

The original alias creation timestamp must not be interpreted as the corrected ownership's historical start date.

The audit must preserve the complete before-state, after-state and actual remediation event time.

No general-purpose alias ownership update API is authorized.

### 9.5. `BLOCK`

Prevent remediation when evidence, identity ownership, dependency safety or contract eligibility cannot be established.

A blocked candidate must include machine-readable reason codes and explanatory diagnostics.

It cannot be approved through an override flag.

### 9.6. Prohibited actions

The following operations are not supported:

```text
MERGE_PLAYERS
DELETE_PLAYER
DELETE_HISTORICAL_GSIS
REPLACE_GSIS
TRANSFER_HISTORICAL_GSIS
FORCE_REASSIGN
AUTO_RESOLVE_CONFLICT
```

Any requirement for these operations must be addressed through a separate contract version.

## 10. Dependency impact analysis

### 10.1. Declared relational dependencies

Discover foreign keys dynamically through PostgreSQL system catalogs.

Inspect references to both:

```text
core.player
core.player_external_id
```

Do not assume that the current five direct player foreign keys represent the complete future schema.

The current verified direct player references include:

| Relation | Column |
|---|---|
| `core.player_external_id` | `player_id` |
| `core.player_game_stats_version` | `player_id` |
| `features.player_game_availability` | `player_id` |
| `features.team_game_qb_context` | `qb1_player_id` |
| `features.team_game_pregame_context` | `qb1_player_id` |

Record constraint definitions, validation state, relevant columns and matching dependent-row counts.

Unknown, unsupported or unvalidated dependency structures must block apply until reviewed.

### 10.2. V1 dependency policy

For `SPLIT_MISLINKED_IDENTITY`, nonidentity functional dependencies on the existing canonical player are blocking.

References to the affected ESPN alias row are also blocking unless their semantics are explicitly covered by an accepted extension.

V1 does not migrate historical canonical statistics, repair dependent feature rows or rewrite publications.

For `ATTACH_VERIFIED_GSIS`, dependencies must be inspected and classified. In accepted Discovery V1 and Planner V1, relevant nonidentity functional dependencies and alias-row dependencies are blocking, as for split. The earlier draft's conditional allowance to preserve such references is not implemented or accepted as a planner eligibility path; any extension requires a separate reviewed contract.

Unknown impact is blocking.

### 10.3. RAW identity references

Inspect relevant GSIS and ESPN identifiers in existing source schemas, including applicable identifier-bearing columns or JSON fields in:

- Weekly player statistics.
- Weekly and snapshot depth charts.
- Play-by-play.
- Injury reports.

RAW references are historical evidence, not automatically functional canonical dependencies.

The analysis must distinguish valid historical appearances from contradictory crosswalks and potentially misattributed records.

RAW records must not be modified to make the evidence agree with the proposed result.

### 10.4. Non-relational dependencies

Review known repository consumers, model artifacts, publication manifests and serialized identifier references.

Record which dependency surfaces were inspected, which were not applicable, and which remain unknown.

Zero direct foreign-key references must never be represented as proof of zero system-wide dependencies.

## 11. Deterministic remediation plan

The plan contract identifier is:

```text
player_identity_remediation_v1
```

The plan must contain:

| Field | Purpose |
|---|---|
| `contract_version` | Remediation contract |
| `resolver_version` | Resolver implementation identity |
| `source_id` | Registered source |
| `selections` | Exact pinned season/run selections |
| `candidate_filter` | Explicit selected pending GSIS identifiers |
| `source_snapshot_fingerprint` | Verified RAW and game/team evidence |
| `external_evidence_fingerprint` | Pinned external evidence |
| `dependency_fingerprint` | Relevant dependency state |
| `identity_state_fingerprint` | Current relevant ownership |
| `plan_fingerprint` | Semantic remediation plan identity |
| `scope_counts` | Per-selection reconciliation |
| `counts` | Scope-wide counts |
| `candidates` | Candidate actions and before/after expectations |
| `diagnostics` | Integrity and blocking findings |
| `created_at` | Incidental report creation clock |

Each actionable candidate must include:

- Pending GSIS.
- Existing canonical owner, where applicable.
- Exact historical GSIS and ESPN identifiers.
- Relevant alias row identities.
- Verified evidence references.
- Contradictory evidence and its resolution.
- Dependency results.
- Proposed action.
- Exact expected before-state.
- Expected after-state.
- Expected mutation counts.
- Affected RAW rows.
- Residual uncertainty.
- Blocking reason codes.

### 11.1. Fingerprint rules

Reuse the existing canonical JSON and source hashing conventions.

Deterministic fingerprints must include semantic evidence, exact identifiers, relevant ownership, dependency state and source provenance.

Exclude:

- Incidental report creation clocks.
- Local artifact paths.
- Display-only output formatting.
- The fingerprint field itself.

Do not exclude actual evidence retrieval clocks, source observation clocks or semantic evidence changes.

Identical inputs and database state must produce identical semantic plan fingerprints.

A changed source selection, evidence artifact, ownership mapping, applicable dependency or approved operation must invalidate the affected plan.

### 11.2. Artifact boundaries

The remediation report must use compact references to verified source evidence where practical.

Do not duplicate the complete historical synchronization preflight JSON merely to represent a small remediation candidate set.

The existing synchronization plan format and fingerprints must not be modified as part of this checkpoint.

A broader redesign of identity preflight artifact storage remains separate.

## 12. Read-only preflight

This section describes the eventual combined preflight and accepted database
discovery stage. The CP3.3b.7 planner is a separate offline transformation with
no database transaction, source read, evidence retrieval or connection.

Remediation preflight must execute inside one read-only REPEATABLE READ transaction.

It must:

1. Validate source selections and source integrity.
2. Verify external evidence artifact checksums and contract eligibility.
3. Discover current identity ownership.
4. Discover direct, indirect and known non-relational dependencies.
5. Classify all selected candidates.
6. Produce exact mutation expectations or blocking diagnostics.
7. Generate deterministic fingerprints.
8. Return scope-wide reconciliation.

It must not:

- Instantiate a mutating PlayerStore workflow.
- Acquire the identity-writer advisory lock.
- Create canonical players.
- Attach or transfer aliases.
- Write operational metadata.
- Generate approvals.
- Modify source evidence.

Local report creation is permitted.

Preflight success means discovery completed successfully. It does not imply that every candidate is actionable or approved.

## 13. Approval manifest

Use a separate contract:

```text
player_identity_remediation_approval_v1
```

The manifest must bind:

- Exact plan fingerprint.
- Source and selected snapshot scope.
- External evidence fingerprint.
- Dependency fingerprint.
- Review reference.
- Individual candidate decisions.
- Exact proposed operations.
- Expected existing ownership.
- Evidence references.
- Applicable risk acknowledgements.

All selected decisions must be enumerated explicitly.

No wildcard approval, approve-all option, implicit approval or force flag is permitted.

A blocked or routed candidate cannot be converted into a mutating action through the approval manifest.

To apply a smaller eligible subset, produce a separately fingerprinted plan for that explicit subset while preserving scope-wide integrity diagnostics.

### 13.1. Illustrative approval structure

The following is the recovered CP3.3b.5 synthetic schema sketch, retained as
historical design context only. It is **not accepted CP3.3b.8A input** and is not
an operational approval. The implemented strict schema is documented in
[Approval V1](player_identity_remediation_approval_v1.md): root review_reference
and explicit reviewed_at replace the old review_id convention; each candidate
has review_reference/review_basis rather than evidence_basis, full candidate and
preservation digests, exact before-state/operations/reference bindings and a
strict risk_acknowledgements object. All root fields and every selected decision
are mandatory. The four decision values are approve, acknowledge, reject and
defer under the exact action matrix. The old illustrative ownership-ID shortcuts
below are not a substitute for those bindings.

Sealing generates no decision, provenance, timestamp or acknowledgement. Only
explicit approve decisions for valid attachment/split proposals can contribute
to complete-batch review eligibility. Acknowledging BLOCK/NO_OP/routing remains
non-mutating; rejection/deferral cannot authorize a subset. Every artifact retains
explicit nonauthorization. Offline consistency alone does not fulfill ID-08's
future authenticated and individually authorized operational approval requirement.

```json
{
  "contract_version": "player_identity_remediation_approval_v1",
  "plan_fingerprint": "<reviewed-plan-fingerprint>",
  "external_evidence_fingerprint": "<reviewed-evidence-fingerprint>",
  "dependency_fingerprint": "<reviewed-dependency-fingerprint>",
  "source_id": 1,
  "selections": [
    {
      "season": 2030,
      "ingestion_run_id": 9001
    }
  ],
  "review_id": "ILLUSTRATION-ONLY",
  "decisions": [
    {
      "pending_gsis_id": "00-9999999",
      "decision": "approve",
      "action": "SPLIT_MISLINKED_IDENTITY",
      "expected_existing_player_id": 9001,
      "expected_historical_gsis": "00-9999998",
      "expected_espn_id": "9999999",
      "evidence_refs": [
        "illustrative-evidence-001"
      ],
      "evidence_basis": "Synthetic example",
      "acknowledge_identity_ownership_change": true,
      "acknowledge_non_bitemporal_resolution": true
    }
  ]
}
```

Strict action-specific schemas must be enforced.

Missing keys, duplicate decisions, unknown identifiers, incorrect owners, mismatched scope, invalid acknowledgements and plan tampering must fail before mutation.

Hashes are integrity references, not digital signatures or proof of operator authorization.

## 14. Transaction and concurrency safety

Operational apply must use a single READ COMMITTED PostgreSQL transaction.

Required execution order:

```text
Validate plan and approval structure
    ↓
Verify pinned external evidence
    ↓
Begin transaction
    ↓
Acquire shared identity advisory lock
    ↓
Check prior remediation audit
    ↓
Protect relevant dependency surfaces
    ↓
Re-read source, ownership and dependencies
    ↓
Compare exact approved preconditions
    ↓
Execute individually approved mutations
    ↓
Validate expected ownership delta
    ↓
Reconcile pinned snapshots
    ↓
Record successful audit
    ↓
Commit
```

The identity advisory lock must be acquired before current-state decisions.

READ COMMITTED is required so a worker waiting for the lock sees previously committed identity changes.

The shared advisory lock protects cooperating identity writers but does not independently prevent writes by every dependent consumer.

Apply must therefore use an explicit dependency-protection strategy, including appropriate transaction-scoped locks on identity and relevant dependency relations, plus an operator-controlled maintenance window.

Lock order, timeout behavior and interaction with existing ingesters must be documented and tested.

Unknown concurrent writers or unsupported dependency structures must block execution.

One failed action rolls back:

- Newly created canonical players.
- New alias links.
- ESPN ownership transfers.
- Audit bookkeeping.
- All other mutations within the approved batch.

No partial-success remediation batch is permitted.

## 15. Audit trail

Use the existing operational audit infrastructure:

```text
meta.ingestion_run
dataset_name = 'player_identity_remediation_v1'
```

A successful mutating batch must record a durable audit in the same database transaction as the identity mutations.

The audit must retain:

- Contract and resolver versions.
- Exact source selections.
- Plan and approval fingerprints.
- External evidence references and hashes.
- Review reference.
- Dependency findings.
- Exact previous ownership.
- Exact resulting ownership.
- Affected alias row identifiers.
- Newly allocated canonical player IDs.
- Mutation counts.
- Before and after identity fingerprints.
- Source reconciliation.
- Actual remediation event clocks.

Recommended counter semantics:

| Counter | Meaning |
|---|---|
| `records_extracted` | Affected source appearances in the executed batch |
| `records_inserted` | Newly inserted external-ID links |
| `records_updated` | Explicit ESPN ownership updates |
| `records_rejected` | Zero for a successful committed batch |

Canonical-player creation counts must be recorded separately in audit parameters.

Existing audit helpers may be reused where their semantics match. Any extension needed to record ownership-update counts must remain narrowly scoped and tested.

Historical audit rows must not be overwritten to conceal previous identity ownership.

Failed transactions must not produce fabricated successful or partially completed remediation records.

## 16. Idempotence and replay

Replaying the exact approved plan and approval must not execute the same mutation twice.

The service must locate a unique successful remediation audit using:

```text
source_id
dataset_name
plan_fingerprint
approval_fingerprint
```

A verified replay requires:

- Exactly one matching successful audit.
- Matching reviewed evidence.
- Matching recorded destination ownership.
- Preserved historical GSIS ownership.
- Matching relevant post-remediation identity state.
- Compatible dependency state.

A successful replay reports:

```text
previously_applied = true
new_canonical_players = 0
new_gsis_links = 0
espn_transfers = 0
```

If the same apparent after-state exists without a matching committed audit, the service must not adopt that state as its own successful prior application.

Changed relevant evidence or ownership requires a new investigation.

A stale replay must never repeat the mutation.

Database commit and local report persistence are separate outcomes. If a report cannot be written after commit, recover the outcome from the durable audit rather than blindly retrying.

## 17. Post-remediation reconciliation

Before commit, verify all expected ownership changes and all preservation requirements.

### 17.1. Source reconciliation

For the same pinned snapshot scope:

```text
source_rows =
    identified_mapped_rows
    + identified_unmapped_rows
    + anonymous_rows
```

Required conditions:

- Source membership unchanged.
- RAW record hashes unchanged.
- Source-integrity diagnostics unchanged and acceptable.
- Anonymous-row population unchanged.
- Every executed pending GSIS resolves to its expected owner.
- Previously valid GSIS ownership remains unchanged.
- No unexpected mapping or alias mutation exists.

### 17.2. Identity reconciliation

Compare the complete pre-mutation and post-mutation ownership inventories against the exact approved delta.

A split may change only:

- Creation of one new canonical player.
- Attachment of the specified pending GSIS.
- Transfer of the specified ESPN alias.

The historical GSIS must retain its original owner.

All other canonical mappings must remain unchanged.

### 17.3. Scope-wide reporting

A subset apply must report unresolved candidates outside the approved subset.

The operation cannot report complete identity recovery while scope-wide unmapped source rows remain.

After commit, an independent read-only Synchronization V1 preflight must be executed against the original selections.

## 18. Compatibility with existing identity writers

The existing ingestion and synchronization workflows must remain functionally compatible.

Normal identity resolution must not acquire arbitrary reassignment capabilities.

After a verified split:

- The historical GSIS must resolve to the historical player.
- The modern GSIS must resolve to the new player.
- The transferred ESPN identifier must resolve to the new player.
- Reprocessing the obsolete historical GSIS–ESPN pair must not silently merge or recreate the previous misassociation.

Existing workflows receiving contradictory ownership must fail safely or follow an explicitly approved conflict-handling contract.

Until compatibility has been demonstrated, identity-writing ingesters must remain operationally paused during remediation.

Any required changes to the ordinary resolver must be minimal, separately documented and covered by regression tests.

## 19. Historical reference cases

The following cases are recovered earlier investigation hypotheses, not accepted current discovery dispositions or operational approvals. The archived CP3.3b.6.3 acceptance reports keep all eight candidates BLOCK; their exact compact ownership/evidence scope governs offline planning and does not establish the factual absence or presence of owners outside that scope.

| Player | Pending GSIS | Reference disposition |
|---|---|---|
| Faion Hicks | `00-0037319` | Route to Synchronization |
| DJ Coleman | `00-0038666` | Route to Synchronization |
| Jacob Kibodi | `00-0039617` | Route to Synchronization |
| Khalid Duke | `00-0039640` | Route to Synchronization |
| Gabe Rubio | `00-0041400` | Potential verified attachment; evidence incomplete |
| Kenneth Harris | `00-0041320` | Potential split; ESPN ownership unconfirmed |
| James Thompson Jr. | `00-0041363` | Potential split; ESPN ownership unconfirmed |
| Blake Miller | `00-0041439` | Potential split; ESPN ownership unconfirmed |

### 19.1. Historical split references

| Historical canonical player | Historical GSIS | Investigated ESPN | Pending GSIS |
|---|---|---|---|
| 5885 | `00-0026836` | `4685970` | `00-0041320` |
| 5848 | `THO581952` | `4693371` | `00-0041363` |
| 5671 | `00-0011237` | `5081450` | `00-0041439` |

The recovered dataset establishes materially different historical and modern persons.

It does not independently establish the correct ownership of the investigated ESPN identifiers.

All three split cases remain blocked pending sufficient ownership evidence.

### 19.2. Historical attachment reference

```text
Canonical player: 5831
Existing ESPN:    4431533
Pending GSIS:     00-0041400
```

The recovered NFLverse Players snapshot does not directly establish the GSIS–ESPN association.

The attachment remains blocked pending sufficient evidence.

### 19.3. No hardcoded production exceptions

The implementation must not embed:

- The eight historical GSIS identifiers.
- The four canonical player IDs.
- Specific historical ESPN identifiers.
- The three pinned ingestion-run IDs.
- Historical row counts.
- Case-specific automatic approval rules.

Historical cases may be represented in documentation and explicitly synthetic regression fixtures.

## 20. Error classification

The following stable diagnostic codes are proposed:

| Code | Meaning |
|---|---|
| `SOURCE_INTEGRITY_FAILURE` | Pinned source validation failed |
| `INVALID_IDENTIFIER` | Candidate identifier is not eligible |
| `EVIDENCE_MISSING` | Required evidence is absent |
| `EVIDENCE_HASH_MISMATCH` | Evidence artifact content differs |
| `EVIDENCE_CONTRADICTION` | Unresolved contradictory evidence |
| `ESPN_OWNERSHIP_UNCONFIRMED` | Correct ESPN ownership is not established |
| `IDENTITY_LINK_UNCONFIRMED` | Required cross-namespace identity link is unconfirmed |
| `PENDING_GSIS_ALREADY_ASSIGNED` | Pending identifier has an unexpected owner |
| `EXISTING_OWNER_MISMATCH` | Current ownership differs from the plan |
| `HISTORICAL_IDENTITY_UNVERIFIED` | Historical identity cannot be established |
| `FUNCTIONAL_DEPENDENCY_EXISTS` | Existing dependent facts prevent V1 remediation |
| `DEPENDENCY_SCOPE_UNKNOWN` | Dependency safety cannot be established |
| `UNSUPPORTED_REMEDIATION` | Required operation exceeds V1 scope |
| `APPROVAL_INVALID` | Approval contract validation failed |
| `STALE_PLAN` | Semantic preconditions changed |
| `CONCURRENT_OWNERSHIP_CHANGE` | Ownership changed unexpectedly |
| `CONCURRENCY_PROTECTION_FAILURE` | Required lock or protection unavailable |
| `POST_RECONCILIATION_FAILED` | Expected identity delta was not achieved |
| `AMBIGUOUS_PRIOR_AUDIT` | More than one matching successful audit exists |
| `AUDIT_PERSISTENCE_FAILURE` | Durable audit could not be recorded |

Errors must be distinguishable from successful read-only discovery containing blocked candidates.

## 21. Implementation structure

Proposed module layout:

```text
src/nfl_quant/core/players/remediation/
    __init__.py
    contracts.py
    evidence.py
    dependencies.py
    plan.py
    approval.py
    repository.py
    reconciliation.py
    service.py
```

Proposed CLI:

```text
scripts/core/remediate_player_identities.py
```

Proposed tests:

```text
tests/core/players/remediation/
```

Proposed documentation:

```text
docs/NFLQuant_PP03_CP3_3b_5_Canonical_Identity_Remediation_Contract_V1.md
docs/player_identity_remediation_v1.md
```

These paths establish the intended separation of responsibilities. Equivalent file organization may be accepted if the implementation documents its rationale and preserves the architectural boundaries.

Existing source validation, hashing, identity locking and audit helpers must be reused rather than independently reimplemented.

## 22. CLI contract

The combined CLI described below is a future specification. Current commands are
`discover_player_identity_remediation.py` (accepted protected read-only discovery)
and `plan_player_identity_remediation.py` (offline local JSON only). No apply or
approval interface is implemented by CP3.3b.7. CP3.3b.8A adds the separate
`validate_player_identity_remediation_approval.py` seal/validate CLI, consuming
only local plan and explicitly authored/sealed review JSON. It has no database,
apply, force, approve-all or subset interface and confers no operational authority.

The proposed CLI defaults to read-only preflight.

Illustrative preflight parameters:

```text
--source-id
--selection
--gsis
--evidence-manifest
--output
```

Operational mutation requires all of:

```text
--apply
--plan
--approval
--evidence-manifest
```

The exact scope, evidence and approval must match the reviewed plan.

The CLI must not provide:

```text
--force
--approve-all
--auto-remediate
--latest
--ignore-dependencies
--ignore-conflicts
```

Exit semantics:

| Exit code | Meaning |
|---|---|
| 0 | Successful preflight or authorized completed apply/replay |
| 1 | Validation, stale state, transaction or report persistence failure |
| 2 | Invalid command arguments |

A preflight returning zero may still contain blocked candidates.

No apply command shall be executed against the operational NFLQuant database during implementation or QA.

## 23. Acceptance test matrix

### 23.1. Evidence and classification

| Test ID | Scenario | Expected |
|---|---|---|
| EV-01 | Valid pinned evidence | Accepted |
| EV-02 | Changed evidence checksum | Block |
| EV-03 | Missing evidence artifact | Block |
| EV-04 | Name-only match | Block |
| EV-05 | Two distinct persons, ESPN ownership unknown | Block |
| EV-06 | Verified attachment evidence | Attachment candidate |
| EV-07 | Verified split evidence | Split candidate |
| EV-08 | Conflicting authoritative evidence | Block |
| EV-09 | Malformed new GSIS | Block |
| EV-10 | Valid legacy historical GSIS retained | Preserve |
| EV-11 | Anonymous RAW identity | No onboarding |
| EV-12 | Normal GSIS-only onboarding | Route to synchronization |

### 23.2. Plan and approval

| Test ID | Scenario | Expected |
|---|---|---|
| PL-01 | Repeated unchanged preflight | Same fingerprint |
| PL-02 | Changed relevant ownership | Different fingerprint |
| PL-03 | Changed dependencies | Different fingerprint |
| PL-04 | Changed evidence | Different fingerprint |
| PL-05 | Incidental report-clock change | Same semantic fingerprint |
| AP-01 | Exact valid individual approval | Accepted |
| AP-02 | Missing candidate decision | Reject |
| AP-03 | Duplicate decision | Reject |
| AP-04 | Changed expected owner | Reject |
| AP-05 | Approval of blocked candidate | Reject |
| AP-06 | Missing required acknowledgement | Reject |
| AP-07 | Tampered plan | Reject |
| AP-08 | Unapproved candidate added to batch | Reject |

### 23.3. Dependencies

| Test ID | Scenario | Expected |
|---|---|---|
| DP-01 | Zero functional dependencies | Eligible if other gates pass |
| DP-02 | Existing canonical statistics on split owner | Block |
| DP-03 | Existing availability references on split owner | Block |
| DP-04 | Existing QB references on split owner | Block |
| DP-05 | Previously unknown FK relation | Review/block |
| DP-06 | Existing alias-row dependency | Block |
| DP-07 | Unknown non-relational impact | Block |
| DP-08 | Dependency appears after approval | Stale plan/block |

### 23.4. Transactions and ownership

| Test ID | Scenario | Expected |
|---|---|---|
| TX-01 | Successful verified attachment | One GSIS link |
| TX-02 | Successful verified split | One player, one GSIS link, one ESPN transfer |
| TX-03 | Historical GSIS ownership preserved | Pass |
| TX-04 | Unrelated mapping preservation | Pass |
| TX-05 | ESPN update affects unexpected row count | Rollback |
| TX-06 | Failure after canonical player creation | Rollback |
| TX-07 | Failure after GSIS attachment | Rollback |
| TX-08 | Failure after ESPN transfer | Rollback |
| TX-09 | Audit insertion failure | Rollback |
| TX-10 | Second candidate fails in batch | Full batch rollback |
| TX-11 | Concurrent identity writer | Serialize or fail safely |
| TX-12 | Dependency-protection timeout | Rollback |
| TX-13 | Read-only discovery attempts mutation | Fail |

### 23.5. Idempotence and compatibility

| Test ID | Scenario | Expected |
|---|---|---|
| RP-01 | Exact committed approval replay | Zero new mutations |
| RP-02 | Matching state without committed audit | Reject |
| RP-03 | Post-remediation ownership changed | Reject stale replay |
| RP-04 | Ambiguous prior audit | Reject |
| RP-05 | Output write fails after commit | Recover through audit |
| RG-01 | Existing Synchronization V1 tests | Pass |
| RG-02 | Existing signed-zero compatibility tests | Pass |
| RG-03 | Obsolete conflicting crosswalk reprocessed | No silent merge |
| RG-04 | RAW source membership | Unchanged |
| RG-05 | Existing mapped source appearances | Preserved |
| RG-06 | Remaining unmapped scope reported | Correct |
| RG-07 | Full repository regression suite | Pass |

## 24. PostgreSQL integration acceptance

SQL-boundary mocks and deterministic fixtures are required but are not sufficient to demonstrate actual PostgreSQL transaction behavior.

Before operational apply eligibility, execute integration tests against a separately authorized disposable PostgreSQL database.

Validate:

- Real advisory-lock behavior.
- READ COMMITTED visibility after lock acquisition.
- Read-only preflight enforcement.
- Exact conditional ownership updates.
- Dependency protection.
- Concurrent-writer conflict handling.
- Full transaction rollback.
- Atomic audit persistence.
- Verified replay.
- Preservation of canonical and external identities.

If no disposable database is available, report integration verification as pending and keep operational apply blocked.

The operational NFLQuant database must not be used as the write-test environment.

## 25. Downstream temporal contract

Identity remediation changes current canonical resolution.

It does not establish when the corrected mapping first became available historically.

The current identity mapping system is not bitemporal.

Future canonical player-game publications must pin:

- Resolver version.
- Identity-resolution fingerprint.
- Exact canonical player IDs.
- Selected RAW membership.
- Source observation clocks.
- Relevant remediation provenance.

Previously published immutable facts must not be silently reinterpreted through current mutable ownership.

Any future correction of an affected publication must follow a separately defined versioning and republication process.

Remediation V1 does not provide historical point-in-time identity reconstruction.

## 26. Operational acceptance gates

Operational remediation remains blocked until all applicable gates pass.

| Gate | Requirement |
|---|---|
| G01 | Contract accepted |
| G02 | Implementation reviewed and merged |
| G03 | Focused QA passed |
| G04 | Full repository regression passed |
| G05 | Disposable PostgreSQL integration passed |
| G06 | External identity evidence independently reviewed |
| G07 | Current dependency analysis complete |
| G08 | Fresh deterministic remediation preflight accepted |
| G09 | Exact individual approval manifest authorized |
| G10 | Intended database and recovery procedure verified |
| G11 | Relevant identity-writing consumers paused or controlled |
| G12 | Operational execution explicitly authorized |

A verified, consistent backup or recovery mechanism must exist before operational identity mutation.

No gate may be bypassed through a CLI override.

## 27. Historical reconciliation target

The recovered historical source scope contains:

| Measure | Recovered baseline | Conditional final target |
|---|---:|---:|
| Source rows | 45,782 | 45,782 |
| Mapped identified rows | 45,714 | 45,731 |
| Unmapped identified rows | 17 | 0 |
| Anonymous rows | 51 | 51 |
| Distinct pending GSIS | 8 | 0 |
| Signed-zero compatibility rows | 132 | 132 |
| Unresolved integrity diagnostics | 0 | 0 |

If the eight reference cases are ultimately verified and approved under their proposed dispositions, the expected combined synchronization and remediation delta is:

```text
new_canonical_players: 7
new_gsis_links: 8
espn_transfers: 3
historical_gsis_transfers: 0
deleted_canonical_players: 0
```

This target assumes four GSIS-only creations, one verified attachment and three verified splits.

It is a conditional historical reconciliation target, not a required production constant or an authorization to achieve those counts regardless of evidence.

If evidence changes, the proposed operations and expected counts must change accordingly.

## 28. Implementation handoff

The recommended implementation sequence is:

1. Evidence contracts and validation.
2. Read-only dependency discovery.
3. Candidate classification.
4. Deterministic remediation planning.
5. Approval contract validation.
6. Controlled transactional execution.
7. Durable audit and replay.
8. CLI integration.
9. Focused and full regression tests.
10. Disposable PostgreSQL integration QA.
11. Read-only operational preflight.
12. Separate operator review and operational approval.

No operational identity remediation is authorized by implementation completion.

## 29. Definition of done

CP3.3b.5 design is complete when:

- Identity invariants are explicit.
- Evidence sufficiency is defined.
- Allowed and prohibited actions are documented.
- Dependency policy is accepted.
- Plan and approval contracts are specified.
- Transaction and concurrency requirements are established.
- Audit and idempotence semantics are explicit.
- Acceptance tests and operational gates are defined.
- Historical cases remain unapproved.
- Implementation scope is bounded.

Successful remediation implementation and QA are subsequent checkpoints.

PP-03 CP3.3c remains blocked until sufficient identity evidence, accepted plans, integration verification and explicit operational authorization are available.

PP-03 CP4 canonical player-game-statistics publication remains outside the scope of this checkpoint.
