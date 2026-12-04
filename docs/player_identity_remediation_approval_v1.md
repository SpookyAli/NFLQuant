# Canonical Identity Remediation Approval Contract & Validation V1

CP3.3b.8A validates explicitly authored offline review data against an exact
accepted remediation plan. It does not authenticate an operator, establish
factual ownership, authorize execution or implement a writer. CP3.3b.8B/8C are
not started. All 15 canonical invariants and reconciliation decisions R01–R15
remain unchanged; future locking, revalidation, atomic audit and replay
requirements remain mandatory.

## Verified predecessor and scope

PR #48 was verified merged. Remote main was fetched at
`62435ebf747eb0d7b0b64dcae7f287bc1c11ab40`; accepted planner head
`4fa98d3f8f4266761c2ce9c19f1df34baf81400f` is an ancestor with identical tree
content. Schema reference remains `8ea40b1635c2`, without accessing or migrating
PostgreSQL. The new isolated branch is
`feat/player-identity-remediation-approval-v1`, worktree
`D:\PycharmProjects\NFLQuant\tmp\pp03-approval-v1`.

Existing worktrees, original dirty checkout, staged empty design draft and stash
are preserved. The original draft remains 46,417 bytes at SHA-256
`8bf7283ee65a9a85273da3c1997ef19194fc0d35cd96d7749234c02ec52703d2`.
All nine operational archive checksums are verified before/after local QA; no
operational evidence artifact is overwritten or committed.

## APIs and identities

| Identity | Exact value |
| --- | --- |
| Approval contract | player_identity_remediation_approval_v1 |
| Validation report | player_identity_remediation_approval_validation_v1 |
| Validation implementation | player_identity_remediation_approval_validator_v1 |
| Required plan contract | player_identity_remediation_v1 |
| Required planner | player_identity_remediation_planner_v1 |
| Required resolver | player_identity_remediation_resolver_v1 |
| Required discovery | player_identity_remediation_discovery_v1 |

`approval.py:seal_approval(plan, authored_manifest)` returns an isolated sealed
manifest. `approval_validation.py:validate_approval(plan, approval)` returns an
isolated compact validation report. `validate_validation_report(plan, approval,
report)` independently regenerates expected report semantics and rejects even a
correctly rehashed contradictory report. `approval_contract.py` owns exact schemas,
risk matrices and fingerprints; `approval_io.py` owns local I/O separately.

Every sealing/validation call first invokes the accepted full `validate_plan()`.
It rechecks embedded discovery, operation replay, dependencies, counts, batch
preservation and explicit nonauthorization. A validated flag or a correct plan
hash cannot bypass this. Obsolete unpublished plans lacking CP3.3b.7.1 preservation
fields are rejected. No second planner/resolver or synchronization approval
validator is introduced. Predecessor schemas and fingerprint algorithms are
unchanged.

## Approval manifest: exact root schema

All keys below are required in a sealed manifest; extra keys are rejected. The
authored schema for sealing omits **only** approval_fingerprint, which must not
already be supplied. IDs/counts are genuine integers; bool/float/string values
cannot replace them. Equality is type-sensitive canonical JSON equality, including
all inherited array ordering and exact identifier strings. No trimming, numeric
coercion, latest-source fallback or candidate subset inference occurs.

| Field | Required type / binding |
| --- | --- |
| contract_version | Exact approval identity above |
| plan_contract_version | Exact validated plan contract_version |
| resolver_version, planner_version, discovery_contract_version | Exact validated plan versions |
| plan_fingerprint, discovery_fingerprint, source_snapshot_fingerprint, external_evidence_fingerprint, identity_state_fingerprint, dependency_fingerprint | Exact SHA-256 strings inherited from the validated plan |
| source_id | Exact positive integer from plan |
| selections | Exact plan array of season/run objects |
| candidate_filter | Exact plan array; all selected identifiers retained |
| batch_preservation_fingerprint | `digest(plan["batch_preservation"])` over the existing exact representation |
| expected_mutation_counts | Exact plan object with all seven proposed-delta counters, including prohibited zero populations |
| review_reference | Explicit nonblank reviewer-supplied string |
| reviewed_at | Explicit reviewer-supplied timezone-aware ISO datetime string |
| risk_acknowledgements | Exact root acknowledgement object below |
| decisions | Exactly one explicit decision object for every plan candidate |
| approval_fingerprint | Required SHA in sealed form; independently recomputed |

review_reference is not an authenticated operator identity. reviewed_at is a
semantic field, retained exactly and fingerprinted; it is not substituted with a
system clock and does not prove when a human reviewed anything. Evidence review
status, file ownership, repository access, CLI invocation and checksums do not
imply approval or authentication.

### Exact candidate decision schema

All 15 fields below are required for every decision, including reject/defer and
non-mutating findings. No optional override fields exist.

| Field | Required type / meaning |
| --- | --- |
| pending_gsis_id | Exact selected candidate string; no wildcard expansion or selector matching |
| decision | approve / acknowledge / reject / defer, subject to action compatibility |
| action | Exact validated candidate action |
| review_reference, review_basis | Explicit nonblank reviewer assertions |
| candidate_fingerprint | `digest(candidate)` over the entire exact validated plan candidate |
| affected_rows | Exact positive candidate count |
| expected_before | Exact candidate object, including existing players, alias PKs, owners, creation clocks and pending owner |
| proposed_operations | Exact ordered operation array, including destinations and full prior ESPN alias identity |
| evidence_refs | Exact object with crosswalk_evidence, external_evidence_refs and external_identity_record_refs copied from the candidate; no subset permitted |
| dependency_refs | Exact candidate dependency_results, including relational_refs and coverage_reference |
| risk_acknowledgements | Exact action/decision-specific object below |
| expected_after_fingerprint | `digest(candidate["expected_after"])`, including null for BLOCK |
| candidate_preservation_fingerprint | `digest(candidate["preservation_requirements"])` |
| expected_mutation_counts | Exact candidate proposed-delta object |

The entire candidate fingerprint also binds source appearances, original discovery
state/disposition/blockers, planner blockers, ownership, legacy GSIS preservation,
symbolic destinations, residual uncertainty and local preservation requirements.
The root preservation digest binds the complete batch partition. Digests avoid
duplicating large immutable after-state/preservation inventories into every
decision; they do not replace the required direct before-state/operation review.
References resolve through the exact validated plan's embedded discovery.

Invalid modern GSIS values legitimately represented as BLOCK remain reviewable
using exact non-mutating decisions. They are not normalized into valid modern
identifiers. Unknown identifiers and wildcard selectors that do not identify an
exact selected candidate are rejected. Duplicate/missing decisions are rejected
before ordering; the approval never silently filters the plan.

## Action and acknowledgement matrix

| Plan action | Allowed decisions | Required decision acknowledgements |
| --- | --- | --- |
| ATTACH_VERIFIED_GSIS | approve, reject, defer | Attachment set for approve; empty object for reject/defer |
| SPLIT_MISLINKED_IDENTITY | approve, reject, defer | Split set for approve; empty object for reject/defer |
| NO_OP | acknowledge, reject, defer | Empty object |
| ROUTE_TO_SYNCHRONIZATION | acknowledge, reject, defer | Routing set for acknowledge; empty object for reject/defer |
| BLOCK | acknowledge, reject, defer | Empty object |

All listed acknowledgement values must be genuine Boolean **true**. Missing,
false, 1, 1.0, text "true", null and unexpected acknowledgement keys are rejected.

Every root object requires:

```text
acknowledge_offline_integrity_not_authentication
acknowledge_no_operational_authorization
```

Attachment approval requires:

```text
acknowledge_identity_attachment
acknowledge_non_bitemporal_resolution
acknowledge_inherited_evidence_and_source_limits
acknowledge_fresh_revalidation_required
```

Split approval requires:

```text
acknowledge_identity_ownership_change
acknowledge_historical_gsis_preservation
acknowledge_historical_source_conflicts
acknowledge_non_bitemporal_resolution
acknowledge_inherited_evidence_and_source_limits
acknowledge_fresh_revalidation_required
```

Routing acknowledgement requires:

```text
acknowledge_separate_synchronization_approval
acknowledge_residual_espn_duplicate_risk
```

The accepted plan validator establishes attachment/split preconditions before
review: exact unassigned pending GSIS, existing ESPN owner, historical identity,
supported evidence, preservation partition and operation order. The approval
cannot alter that state. Splits bind CREATE_CANONICAL_PLAYER, INSERT_GSIS_ALIAS,
TRANSFER_ESPN_ALIAS in that order, with a symbolic new owner, exact previous ESPN
alias row and creation clock, and unchanged historical GSIS ownership. No surrogate
IDs are allocated/predicted, and transfer is not deletion/reinsertion.

Historical-source-conflict acknowledgement accepts the obligation to preserve and
handle historical evidence through the future reviewed resolution contract. It
cannot waive contradictory evidence, incomplete investigation, unknown dependencies
or blockers. Acknowledged BLOCK remains blocked; acknowledged routing does not
authorize synchronization; NO_OP does not create operations. Reject/defer preserve
all original proposal bindings and must carry an empty approval-risk object.

## Sealing and deterministic fingerprints

Sealing validates the complete supplied plan and authored review, orders decisions
lexicographically by their exact pending identifier, and adds the fingerprint.
It does not generate decisions, fill risks, invent review text/clocks, repair
operations, select a subset or modify the plan. A sealed manifest requires the
canonical decision order; differently ordered sealed decisions are rejected even
if their canonical fingerprint would be equal. Authored decisions may be unordered.

`approval_fingerprint = digest(approval excluding only approval_fingerprint, with
decisions in canonical identifier order)`. Accepted `digest` uses the existing
canonical JSON/source-hashing primitive with its value wrapper. All semantic
review content, especially reviewed_at, remains hashed. Inherited plan arrays are
not sorted or normalized. Object-key presentation and incidental plan-created_at
differences do not change review identity when the exact semantic plan is the same.
Review reference/basis/time, decisions, acknowledgements and bindings remain
semantic. The public fingerprint helper hashes content but does not validate it;
correct rehashing never makes invalid review data acceptable.

## Complete-batch review semantics

Valid review data requires exact enumeration and compatible individual decisions.
It may explicitly reject, defer or acknowledge blockers without being malformed.
No approved subset is exposed as an executable batch.

`complete_batch_review_eligible` is true only when the fully validated plan is
complete-mutation-batch eligible, has at least one mutating candidate, has no BLOCK,
every selected mutation is approved, every selected NO_OP/routing is acknowledged,
no decision rejects/defers, and every binding/acknowledgement is valid. It still
does not authorize execution. A smaller scope requires separate discovery, plan
and approval artifacts. Scope-wide unresolved source rows remain reported even
when a selected subset is internally review-eligible.

`review_coverage_status="COMPLETE"` means every selected candidate has a decision.
`review_complete` means no decision is deferred: explicit rejection completes
that review but prevents mutation-batch eligibility. Acknowledging a BLOCK can
complete a review of the finding without resolving it. Pure NO_OP/routing plans
can have completed reviews, but never mutation-batch eligibility.

## Exact validation report schema

The deterministic report has no generated creation/review clock. All fields below
are required; `validate_validation_report` recomputes the complete expected object
and requires type-sensitive equality, not just a matching hash.

| Fields | Types / semantics |
| --- | --- |
| contract_version, validator_version, approval_contract_version, plan_contract_version, resolver_version, planner_version, discovery_contract_version | Exact identities above |
| approval_fingerprint, plan_fingerprint, discovery_fingerprint | Exact validated SHA strings |
| source_id, selections, candidate_filter, scope_counts | Exact validated selected scope |
| review_reference, reviewed_at | Explicit semantic root review provenance |
| candidate_count | Exact selected population size |
| decision_counts | All four decision names mapped to nonnegative integer counts |
| plan_action_counts | All five accepted plan actions mapped to nonnegative integer counts |
| validation_status | VALID_REVIEW_DATA |
| plan_semantics_validated, approval_manifest_validated, exact_plan_binding_verified, individual_decisions_consistent | Boolean true after successful validation |
| review_coverage_status | COMPLETE |
| review_complete, complete_batch_review_eligible | Derived Booleans as above |
| plan_proposed_mutation_counts | Full validated proposal delta; not mutations performed or an approved subset delta |
| source_counts, scope_unresolved_source_rows | Original scope-wide reconciliation and unresolved count |
| blocking_review_reasons | Sorted reason-code array; empty only for review-eligible mutation batch |
| verification_limitations | Exact implementation-defined limitation strings |
| safety | Exact object described below |
| validation_fingerprint | `digest(report excluding only validation_fingerprint)` |

Blocking reasons are PLAN_NOT_MUTATION_BATCH_ELIGIBLE, NO_MUTATING_CANDIDATES,
BLOCKED_PLAN_CANDIDATES, REJECTED_CANDIDATES and DEFERRED_CANDIDATES, as applicable.
Noneligible reports retain the whole proposed delta clearly labeled as proposed.
No candidate operation array or authorized candidate subset is emitted in reports.

Safety has integer-zero database_connections/database_mutations; all remaining
keys are Boolean false: identity_writer_lock_requested,
operational_metadata_written, external_network_retrieval, operator_authenticated,
fresh_source_state_verified, fresh_dependency_state_verified,
original_evidence_bytes_reverified, evidence_authenticity_verified,
factual_identity_verified, operationally_authorized,
executable_instructions_generated, approved_subset_generated, decisions_generated.
The report is review evidence, not an authentication assertion or future apply token.

## Offline CLI and bounded persistence

```powershell
python scripts/core/validate_player_identity_remediation_approval.py seal `
    --plan <plan.json> --manifest <fully-authored-review.json> `
    --output <new-sealed-approval.json>

python scripts/core/validate_player_identity_remediation_approval.py validate `
    --plan <plan.json> --approval <sealed-approval.json> `
    --output <new-validation-report.json>
```

No database, apply, force, approve-all, wildcard expansion or subset flags exist.
Help needs no operational settings. Exit 0 means successful artifact delivery,
including valid noneligible review data; exit 1 means validation/integrity/input/
persistence failure; exit 2 means invalid CLI arguments. Console output separates
valid review data from review eligibility and always states nonauthorization.

Plan input is capped at **128 MiB**; review input and rendered approval/report
output are capped at **64 MiB**. Plans embed discovery and multiple symbolic/
preservation structures, so discovery's 32 MiB limit is not reused as a plan-file
limit. Review carries direct before-state/operation bindings but digests for large
immutable candidate/after-state/preservation objects. These are fail-closed file
guards, not promises to accept arbitrary whitespace or unlimited review text.
Existing JSON depth 32, collection 100,000 and traversal 2,000,000 protections and
accepted plan candidate/expansion bounds remain in force.

The reader consumes at most the applicable cap plus one byte in bounded 1 MiB
chunks. Oversize input fails without truncation. Formatted output size is checked
before file creation; UTF-8 LF output keeps byte accounting platform-independent.
Inputs and existing outputs are preserved through collision checks and exclusive
creation, including racing writers. Persistence/close failures never print saved
success; a partial new file from an OS failure remains unconfirmed. No database
outcome or audit is created. Local paths/pretty formatting are not fingerprinted.

Stable errors include APPROVAL_PLAN_INVALID, APPROVAL_SCHEMA_INVALID,
APPROVAL_VERSION_MISMATCH, APPROVAL_BINDING_MISMATCH,
APPROVAL_DECISION_POPULATION, APPROVAL_DECISION_INCOMPATIBLE,
APPROVAL_DECISION_ORDER, APPROVAL_RISK_ACKNOWLEDGEMENT,
APPROVAL_FINGERPRINT_MISMATCH, APPROVAL_REPORT_INVALID, APPROVAL_INPUT_LIMIT,
APPROVAL_INPUT_INVALID, APPROVAL_OUTPUT_LIMIT, APPROVAL_OUTPUT_ALREADY_EXISTS and
APPROVAL_OUTPUT_NOT_SAVED. Missing/extra acknowledgement keys are schema errors;
present non-true values are risk errors. Invalid data is distinct from a valid
but noneligible report.

## QA, archive acceptance and remaining obligations

All historical review artifacts are labeled SYNTHETIC QA with fixed synthetic
review clocks and basis text. They are not actual operator decisions about
historical identities. The accepted planner generates both archived plans at
fingerprint `1e6eda171563143fae45d7c607d005247fbde6b87b715703d569a0e3be4e1851`.
Original discovery/plan fingerprints remain unchanged. Historical reconciliation
is 45,782 source rows = 45,714 mapped identified + 17 unmapped identified + 51
anonymous, eight pending identities and 132 signed-zero compatibility rows.
All eight BLOCK candidates and 17 appearances remain preserved, with zero proposed
mutations. Explicit acknowledgement is valid review data and is not review-eligible
as a complete mutation batch. All 16 attempts to approve a BLOCK across the two
runs are rejected, plus four missing/duplicate-population, two added-operation
and two authorization-override attempts (24 negative attempts total).

Equivalent historical plans and equivalent authored QA reviews produce identical
sealed reviews and validation reports. Original evidence archive files remain
untouched. Generated QA artifacts stay under ignored worktree tmp/, not in the
operational archive or commit. No PostgreSQL discovery is rerun.

Synthetic tests use accepted integrated discovery/planner fixtures for attachment,
split, independent batches, mixed mutation/NO_OP/routing/BLOCK, pure non-mutating
reviews, separately planned subsets, rejection/deferral and invalid BLOCK strings.
Adversarial tests cover all required fields, full-plan revalidation, typed binding
and risk failures, operation/ownership/preservation tampering, source/evidence/
dependency mismatches, correctly rehashed invalid reviews/reports, strict JSON,
Unicode, output collisions/races and resource limits. Database engine/connect,
network and PlayerStore tripwires cover pure APIs and both CLI commands.

### Historical fingerprint and fresh-process observations

Both independent runs produce synthetic QA approval fingerprint
`09513d8b1189b5e70f94cf563901b9dc13e75b264f0be93451efa98d8b0c21b2`
and validation fingerprint
`8f2c1868ffbb5d1bac73d37e0784ae4a6f1da80187e539b9ca18e33dcc6d85f2`.
The sealed review and validation semantics are identical across incidental plan
creation-clock differences. No operational historical approval is generated.

A fresh Windows process with database/network/PlayerStore tripwires loaded both
accepted plans and authored QA reviews, sealed and validated each, independently
revalidated each report, and saved the new artifacts in **0.078130 seconds**
(excluding interpreter/import startup). Peak process working set including imports
was **81.727 MiB**. Serialized sizes per run were 128,031 bytes for the existing
plan input, 14,112 bytes for the authored QA review input, 13,846 bytes for the
sealed UTF-8 LF approval and 4,712 bytes for the UTF-8 LF report. Input files retain
their existing CRLF formatting; presentation/newline differences are not semantic.
These are observations on this machine, not operational performance acceptance
budgets. No discovery or RAW scan was repeated to obtain these measurements.

### Final offline QA

| Check | Result |
| --- | --- |
| New approval tests | 276 passed: 35 acceptance/determinism/report, 203 adversarial, 38 I/O/CLI/resource cases |
| Remediation pytest | 711 passed in 22.62s |
| Synchronization pytest | 104 passed in 0.56s |
| NFLverse ingestion pytest | 189 passed in 0.75s |
| Full pytest | 3,998 passed in 54.22s |
| Ruff check . | All checks passed |
| Focused Ruff format --check | 9 new Python files already formatted |
| Root/seal/validate CLI help | Passed, exit 0 |
| Unsupported CLI --apply | Rejected, exit 2 |
| Git diff --check | Passed |
| Historical acknowledgement QA | Both runs valid, 8 acknowledged BLOCK candidates, review eligibility false, zero proposed mutations |
| Historical negative attempts | All 24 rejected; no operational approvals |
| Archive custody | All 9 original checksums verified before and after acceptance |
| Design custody | Original size/hash, empty staged version and stash preserved; all 15 invariants and R01–R15 retained verbatim |

No tests failed or were skipped in these final gates. There are zero operational
database connections, mutations and external evidence retrievals in this checkpoint.
PostgreSQL transactional integration is **NOT EXECUTED** and outside CP3.3b.8A.
No database connectivity, writer, operational audit, approval of factual historical
identities, new resolver or migration is implemented. F012 (8,244.72 MiB discovery
peak) and F013 (408,647 historical PBP versions against a 500,000 limit) stay open.

Future CP3.3b.8B must establish resource profiling, current-state revalidation,
lock ordering, dependency protection, concurrent-writer/maintenance-window strategy,
stale approval rejection and compatibility with existing writers. CP3.3b.8C must
preserve one READ COMMITTED transaction, shared lock 736241901, exact reviewed
preconditions, conditional ESPN transfer, historical/unrelated ownership,
full rollback, atomic successful audit, audit-backed replay and exact post-mutation
reconciliation. There is no partial writer or deferred atomic audit guarantee.
