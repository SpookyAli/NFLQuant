# Deterministic Canonical Identity Remediation Planner V1

CP3.3b.7 implements offline review data only. It does not implement approval,
apply, operational audit, database access or factual identity verification.
CP3.3b.8 is not started. The reconciled
[canonical contract](NFLQuant_PP03_CP3_3b_5_Canonical_Identity_Remediation_Contract_V1.md)
preserves all 15 identity invariants and remains subject to final operator review.

## Verified baseline and custody

PR #47 was verified merged; remote main was fetched. Actual main baseline is
`9c2489758e5e804b6ea9a837a7f3ed4aa8e3d5a8`. Accepted discovery head
`2215ee04f0ebba2e0f0f96f187541793a53e97fe` is its ancestor with identical tree
content (ordinary merge provenance, not an assumed squash/rebase equivalence).
Schema reference is `8ea40b1635c2`; no database was accessed or migrated.
Implementation worktree: `D:\PycharmProjects\NFLQuant\tmp\pp03-planner-v1`, branch
`feat/player-identity-remediation-planner-v1`.

The original extensionless CP3.3b.5 design was explicitly read as UTF-8 and
verified at 46,417 bytes / SHA-256
`8bf7283ee65a9a85273da3c1997ef19194fc0d35cd96d7749234c02ec52703d2`.
Its bytes, original location and empty staged addition remain preserved, as does
the existing stash. The new `.md` copy records every substantive reconciliation
decision R01–R12, including the stricter accepted attachment dependency policy,
historical hypotheses versus accepted BLOCK findings and future apply obligations.

## Architecture and API

- `discovery_validation.py`: strict compact report/inventory/membership validation.
- `plan_evidence.py`: compact evidence binding validation using accepted helpers.
- `plan_coverage.py`: recorded dependency proof replay and PBP reconciliation.
- `plan_contract.py`: versions, strict scalar/resource contracts and hashing.
- `planner.py`: pure deterministic `build_plan(discovery, created_at=None)`.
- `plan_validation.py`: `validate_plan(plan, discovery=None)`, including independent
  symbolic operation replay and exact companion binding.
- `plan_io.py`: bounded local JSON loading and exclusive output creation.

The pure functions accept JSON-shaped data, return isolated data and do not read
files, construct an engine/session/PlayerStore, consult settings, retrieve evidence
or acquire locks. The optional creation clock is caller-supplied incidental data;
without it, the discovery creation clock is reused. Existing classification,
connected-scope, evidence and reachability helpers are reused; there is no second
identity resolver. Importing their SQL definitions does not initialize a database.
Discovery and Synchronization V1 production code and fingerprints are unchanged.

## Discovery input schema

Only `player_identity_remediation_discovery_v1` with
`player_identity_remediation_resolver_v1` is accepted. This is the actual compact
producer schema, including CRD-F009–F011 accounting, not a new discovery format.
All listed keys are required unless explicitly marked optional. Contract objects
reject extra keys. Lists are JSON arrays, not tuples. Dictionaries have string
keys. IDs are genuine positive integers (never bool, float or text); counts are
genuine nonnegative integers. SHA values are lowercase 64-character hex strings.
Clocks are nonblank, timezone-aware ISO datetime strings, retained exactly.
Identifier strings are not trimmed or coerced. ESPN identifiers are positive
ASCII digit strings, preserving leading zeroes. JSON duplicate keys, nonfinite
numbers, invalid Unicode and non-JSON-shaped Python values are rejected.

| Root key | Type / rules |
| --- | --- |
| contract_version, resolver_version | Exact versions above |
| created_at | Aware clock; the sole incidental discovery field |
| source_id | Positive integer |
| selections | Nonempty array of `{season, ingestion_run_id}`; season integer 1920–32767; one positive run per distinct season |
| candidate_filter | Nonempty array of distinct nonblank pending identifiers; exact candidate population |
| source_snapshot_fingerprint, external_evidence_fingerprint, identity_state_fingerprint, dependency_fingerprint, discovery_fingerprint | SHA strings |
| scope_counts | One exact `{season, ingestion_run_id, source_rows, already_mapped_rows, unmapped_rows, anonymous_rows}` object per selection |
| counts | Exact nonnegative counters: source_rows, mapped_identified_rows, unmapped_identified_rows, anonymous_rows, signed_zero_compatibility_rows, total_pending_identities, selected_candidates, blocked_candidates |
| candidates | Distinct candidate objects below; no subset silently removed |
| diagnostics | Array of `{raw_player_stats_id, code}` source-integrity findings from the accepted producer |
| coverage | Exact coverage object below |
| evidence_inventory | Exact compact inventories below |
| safety | Exact accepted producer safety object; all Boolean flags false and mutation counters genuine integer zero |

Source diagnostic codes are UNMAPPED_GAME, SEASON_PHASE_MISMATCH,
INSUFFICIENT_GAME_DATE, UNMAPPED_OR_AMBIGUOUS_TEAM and GAME_TEAM_MISMATCH.
Safety keys are database_mutations_requested, identity_writer_lock_requested,
canonical_players_created, external_ids_inserted, external_ids_updated,
external_ids_deleted, operational_metadata_written, external_network_retrieval,
approval_generated, executable_plan_generated and operationally_authorized.
Only the four creation/external-ID counters are integer zero; the others are
Boolean false. Zero and false are not interchangeable.

Each scope and aggregate satisfies source = mapped + unmapped + anonymous.
Scope sums equal aggregate counts; signed-zero rows do not exceed source rows.
Selected appearances fit their mapped/unmapped selection populations, and valid
selected pending identities do not exceed scope-wide pending identities. Full
unselected RAW records are absent and are not falsely revalidated.

### Candidate objects

| Keys | Type / rules |
| --- | --- |
| pending_gsis_id | Nonblank exact string; a malformed new GSIS is permitted only as BLOCK with INVALID_IDENTIFIER |
| affected_rows | Positive integer, exactly the number of source_appearance_refs |
| source_appearance_refs | Array of exact `{raw_player_stats_id, ingestion_run_id, source_record_hash, source_game_id, season, week, observed_at}` objects; positive IDs/week, SHA hash, nonblank game and aware clock; season/run in selections; observation memberships and selected appearance grains unique as defined below |
| investigated_identifiers | Exact `{gsis: [strings], espn: [strings]}` with distinct values; includes pending GSIS |
| canonical_ownership, relevant_aliases | Distinct positive player and alias IDs resolving to inventories |
| crosswalk_evidence, external_evidence_refs, external_identity_record_refs | Distinct SHA references resolving to their corresponding inventories |
| dependency_results | Exact `{relational_refs: [dependency SHA IDs], coverage_reference: "coverage"}` |
| state | already_resolved, route_to_synchronization, verified_attachment_candidate, verified_split_candidate, identity_conflict, insufficient_evidence, dependency_conflict or invalid_identifier |
| disposition | NO_OP, ROUTE_TO_SYNCHRONIZATION, POTENTIAL_ATTACH_VERIFIED_GSIS, POTENTIAL_SPLIT_MISLINKED_IDENTITY or BLOCK |
| blocking_reason_codes | Distinct accepted Discovery V1 diagnostic strings; nonempty exactly when BLOCK |
| evidence_status | SUPPORTED or UNCONFIRMED |
| dependency_status | CHECKED, UNKNOWN or CONFLICT |
| uncertainties | Distinct nonblank strings |
| requires_operator_review, operationally_authorized | Exactly true / false |

Complete recorded scopes must reproduce candidate-local alias/owner/crosswalk,
external-record and related-claim references using accepted connected-scope
semantics. Structurally self-consistent incomplete scopes remain valid blocked
data, never zero dependencies. Missing/dangling inventories cannot be safely
planned and are rejected rather than weakened into positive proposals.
Dangling references, duplicate candidates, incompatible inventory ownership,
incorrect primitive types and impossible counts are validation errors.

CRD-F016 additionally requires one selected appearance at
`(season, ingestion_run_id, source_game_id, pending_gsis_id)`. Different RAW IDs
cannot manufacture multiple appearances at that grain, even with consistently
adjusted counts and a correctly recomputed discovery fingerprint. Duplicate
grains raise DUPLICATE_SOURCE_APPEARANCE; rows are never silently dropped or
affected-row counts rewritten. The existing `(raw_player_stats_id, ingestion_run_id)`
membership uniqueness and immutable-version provenance checks remain in force.
Distinct games, distinct players within a game and valid multiple-season
selections remain representable. This checks retained compact appearances only;
it does not reverify complete RAW membership or original source hashes.

### Compact evidence inventory

The exact keys are external, records, identity_records, crosswalk, aliases and
players. No full synchronization snapshot is embedded.

- `players`: `{player_id, created_at}` rows, unique existing IDs and aware clocks.
- `aliases`: `{player_external_id, player_id, namespace, external_id, created_at}`
  rows; unique primary keys and namespace/external-ID keys; namespace gsis/espn;
  every owner exists. Existing legacy GSIS strings are preserved exactly.
- `crosswalk`: digest-keyed exact `{era, raw_depth_chart_id, ingestion_run_id,
  source_partition_season, source_record_hash, gsis_id, espn_id, observed_at,
  run_finished_at}` records. Era is weekly/snapshot; IDs positive; identifier
  values may be null. Digests are recomputed over the full retained row.
- `external`: accepted manifest keys contract_version, review_reference,
  artifacts, claims and dependency_review. Artifact keys are artifact_id,
  evidence_category (E3/E4/E5/E6), provider, source_locator, retrieved_at_utc,
  sha256 and media_type (text/csv or application/json). Producer-local relative
  paths were removed by discovery; the planner does not open original artifacts.
- Claims have claim_id, claim_type, applicable_identifiers, evidence_refs,
  review_reference, review_status (reviewed/incomplete/rejected) and limitations.
  Claim types are GSIS_ESPN_PAIR, DISTINCT_PERSONS, ESPN_OWNERSHIP,
  CONTRADICTION_RESOLUTION and NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND.
  Reference SHA keys are restored to actual compact references for the accepted
  manifest/evidence semantic helpers; no external records are retrieved.
- `records`: digest-keyed `{reference, record_identity, evidence_category,
  provider}` entries. Each reference has artifact_id, record_locator,
  selected_fields (nonempty object), record_fingerprint. CSV locators are positive
  data-record ordinals; JSON locators are empty or escaped pointers. Artifact,
  locator, full-record fingerprint, provider/category and known selected identity
  projections must agree exactly with the identity record.
- `identity_records`: record-identity keyed `{artifact_sha256, record_locator,
  record_fingerprint, identity_projection}`. Projection keys are record_type,
  fields, identifier_states, assertion_states and supported (Boolean). Identity
  fields are gsis_id, espn_id, historical_gsis_id, pending_gsis_id,
  corrected_gsis_id. Assertion fields are distinct_persons,
  supersedes_historical_pair, no_additional_identity_conflict_found and
  investigation_complete. The optional resolves_record_fingerprints field follows
  accepted exact-correction semantics. MISSING/NULL/EMPTY/VALUE/INVALID identifier
  states and MISSING/NULL/TRUE/FALSE/MALFORMED assertion states are checked against
  the retained fields. Record types are IDENTIFIER_PAIR/CORRECTION/IDENTITY_REVIEW.
  A compact projection cannot upgrade an unsupported original record. Full record
  bytes/fingerprints are referenced, not reconstructed from partial projections.

CRD-F015 checks physical record identity separately from digest-keyed record
identity. A physical external location is exactly
`(artifact_sha256, media_type, canonical_record_locator)`: the accepted positive
integer CSV data-record ordinal, or accepted empty/escaped JSON pointer. Existing
locator validation and record-identity hashing semantics are unchanged. Every
representation of that location must have one complete record fingerprint and
the same retained mandatory identity projection, including assertion states and
support status. Conflicts raise PHYSICAL_EVIDENCE_CONFLICT, even when individual
record identities, reference digests, discovery and plan hashes are all correct.
Original bytes are not reconstructed from compact projections.

Repeated claims and multiple manifest artifact IDs may reference the same
physical record. Immutable content aliases do not create independent evidence.
Different physical locators may contain identical content, but the existing split
requirements for distinct record identities AND distinct complete-record
fingerprints still apply. No factual independence or authenticity is inferred.
For depth-chart crosswalks, `(era, raw_depth_chart_id)` identifies one exact
immutable retained record, including hash, identifiers, ingestion provenance,
partition and clocks. Conflicting representations raise
PHYSICAL_CROSSWALK_CONFLICT. Weekly and snapshot records with equal numeric IDs
remain separate physical namespaces. No RAW/source hashing algorithm changes.

### Coverage and dependency objects

Coverage keys are verified_relational_dependencies, reviewed_non_relational_surfaces,
unresolved_dependency_surfaces, raw_identifier_surfaces, crosswalk_scope_complete,
external_artifacts and external_investigation. Unknown surfaces remain explicit.

Each relational result binds referencing_schema/table/columns,
referenced_schema/table/columns, constraint_name, constraint_definition,
constraint_validated (Boolean), dependency_id, counts, coverage_status, category
and dependency_path; diagnostic is optional/null or a nonblank string.
dependency_id is the exact digest of the nine FK metadata fields. Counts are
`{target_id, matching_rows}` objects over the full recorded player/alias root
population. Categories are identity_dependency_rows, functional_dependency_rows,
alias_dependency_rows or unknown_dependency_rows. Status is INSPECTED, UNKNOWN,
UNSUPPORTED or PROVEN_UNREACHABLE.

PROVEN_UNREACHABLE additionally requires referencing_relation,
referenced_relation, root_identity_scope `{player_ids, alias_ids}`,
supporting_dependency_refs, proof_basis and limitations. Recorded migration-0024
proofs are replayed using the accepted helper: exact validated FK shape, complete
root scope and every incoming/alternate path must support scoped emptiness.
Missing/nonzero/changed/cyclic/unsupported paths and dangling proof references
cannot be silently accepted. This verifies recorded consistency, not live database
visibility. Relevant nonidentity functional rows and alias dependencies block both
attachment and split. RAW references never authorize ownership or become automatic
functional dependencies.

Non-relational reviews use `{surface, scope, review_reference, status, limitations}`;
status reviewed/not_applicable/unresolved. All seven accepted review surfaces
must be covered without limitations before a positive proposal can survive.
External artifact coverage is `{artifact_id, artifact_sha256, coverage_status,
records_total, records_inspected, diagnostic}`; total may be null only for
incomplete collections. External investigation is `{records_scanned,
matching_records, retained_records, diagnostics, limits}`; scanned totals reconcile
to artifact coverage and retained count to the compact identity inventory.

All seven RAW surfaces use surface, identifier_namespace, coverage_status,
matching_rows, applicable_seasons, eligible_evidence_rows and limitations.
Basic surfaces have null verified fields when UNKNOWN. PBP uses its exact
[48-field contract](pbp_player_identifier_surface_v1.md), with the additional keys
contract_version, counts_complete, counts, field_states, top_level_keys,
unexpected_identifier_keys, reviewed_exclusions, derived_fields, source_references,
matching_evidence_fingerprint, diagnostics and complete. Its applicable_seasons
remains an array even when UNKNOWN. Matching references preserve RAW/run/game/play
IDs, hashes, clocks, field/category, identifier namespace/value and Boolean
run_eligible. Matching eligible/noneligible versions and occurrences reconcile to
references; global run counts reconcile separately. Multiple fields count once per
RAW version, and multiple versions may represent one play. UNKNOWN counters are
partial; matching_rows and eligible_evidence_rows remain null. A run's eligibility
is not original payload/hash verification or factual ownership evidence.

## Integrity and fingerprint boundaries

Independent checks recompute:

1. discovery_fingerprint over the exact report excluding only created_at and the
   discovery_fingerprint field, using accepted `digest` canonical JSON.
2. identity_state_fingerprint over `{aliases, players}` in producer payload order.
3. dependency_fingerprint over `{dependencies: {verified_relational_dependencies,
   reviewed_non_relational_surfaces, unresolved_dependency_surfaces}, raw: ...}`.
4. Digest-keyed crosswalk/reference identities and matching PBP evidence digests.
5. Compact projection, membership, ownership, claim and proof consistency.

source_snapshot_fingerprint and external_evidence_fingerprint are inherited and
bound because compact reports omit their complete semantic inputs. Original RAW
payloads, source membership and original evidence bytes are not reverified.
Checksums are not signatures, authenticity checks or authorization. A correctly
rehashed inconsistent report/plan still fails semantic validation.

## Actions, symbolic state and preservation

| Discovery | Plan action | Proposed operation order | Delta: players / GSIS / ESPN transfers |
| --- | --- | --- | --- |
| NO_OP | NO_OP | None | 0 / 0 / 0 |
| ROUTE_TO_SYNCHRONIZATION | ROUTE_TO_SYNCHRONIZATION | None | 0 / 0 / 0 |
| POTENTIAL_ATTACH_VERIFIED_GSIS | ATTACH_VERIFIED_GSIS | INSERT_GSIS_ALIAS | 0 / 1 / 0 |
| POTENTIAL_SPLIT_MISLINKED_IDENTITY | SPLIT_MISLINKED_IDENTITY | CREATE_CANONICAL_PLAYER, INSERT_GSIS_ALIAS, TRANSFER_ESPN_ALIAS | 1 / 1 / 1 |
| BLOCK | BLOCK | None | 0 / 0 / 0 |

Positive findings are rechecked with accepted classification/evidence helpers;
unsupported positives are conservatively downgraded. BLOCK is absorbing.
Split support must have exact direction, sufficient reviewed ownership and
correction support, distinct record identities AND distinct full-record
fingerprints. Incomplete investigations cannot be waived. There are no fabricated
surrogate IDs, implicit ownership choices or destructive operations.

Existing owner: `{"kind":"existing_player","player_id":9001}`.
New owner: `{"kind":"new_player","logical_ref":"new_player:gsis:00-9999999"}`.
These are illustrative values, not production exceptions.

Before-state is exact `{players, aliases, pending_owner}`; pending_owner is an
existing reference or null. After-state is null for BLOCK; otherwise it contains
existing_players (exact preserved rows), new_players (symbolic references), aliases
and pending_owner. Existing after-aliases retain primary key, namespace,
external_id and created_at; player_id is represented by an explicit owner reference.
New aliases contain only namespace/external_id/owner, without IDs or clocks.

INSERT_GSIS_ALIAS has operation/namespace/external_id/destination.
CREATE_CANONICAL_PLAYER has operation/destination. TRANSFER_ESPN_ALIAS has
operation/expected_alias/destination, where expected_alias is the complete exact
existing row, including previous player_id and creation clock. Transfer is never
delete/reinsert. The old GSIS remains attached to its original owner. Existing
clocks are provenance, not corrected ownership start times.

## Exact plan schema and batch semantics

Root keys are contract_version=`player_identity_remediation_v1`,
resolver_version=`player_identity_remediation_resolver_v1`,
planner_version=`player_identity_remediation_planner_v1`, discovery_contract_version,
discovery_fingerprint, source_id, selections, candidate_filter,
source_snapshot_fingerprint, external_evidence_fingerprint, identity_state_fingerprint,
dependency_fingerprint, scope_counts, counts, candidates, diagnostics,
expected_mutation_counts, integrity_verification, safety, created_at,
plan_fingerprint, discovery_binding, batch_status and batch_preservation. All are required and non-null
except specifically nullable candidate state fields. Discovery-related types are
as above. The exact compact discovery companion is embedded in discovery_binding
without its incidental created_at; every plan reference remains resolvable without
another file or the full historical synchronization artifact.

Plan candidates retain pending_gsis_id, affected_rows, source_appearance_refs,
investigated_identifiers, canonical_ownership, relevant_aliases, crosswalk_evidence,
external_evidence_refs, external_identity_record_refs, dependency_results and
uncertainties, with original discovery_state, discovery_disposition and
discovery_blockers. They add action, expected_before, expected_after,
proposed_operations, expected_mutation_counts, preservation_requirements and
planner_blockers. requires_operator_review is true and operationally_authorized
false. All candidate keys are required; only BLOCK's expected_after, absent
pending ownership, absent transferred_alias_identity and absent
transferred_alias_expected_owner are null.

Preservation requirements bind exact existing_player_rows, unchanged_alias_rows,
historical_gsis_aliases, transferred_alias_identity (the exact transfer identity
without its mutable owner, or null), transferred_alias_expected_owner (the exact
previous existing-player reference, or null), and
batch_preservation_reference=`"batch_preservation"`. These describe only local
preservation and link to the single batch inventory. The former per-candidate
unaffected_alias_refs field is removed: an alias outside one candidate's scope
may legitimately transfer under another independent split in the same batch.

CRD-F014 defines one required batch_preservation object with exactly:

| Key | Required type and semantics |
| --- | --- |
| existing_player_rows | Canonically ordered array of every exact existing `{player_id, created_at}` row in the recorded inventory; all remain preserved |
| unchanged_alias_rows | Canonically ordered exact existing alias rows, including player_id and creation clock, whose ownership must remain unchanged |
| transferred_alias_rows | Canonically ordered array of `{expected_alias, destination}`; expected_alias is the complete exact previous ESPN alias row and destination is its candidate-bound symbolic new owner |

The builder derives the partition from final proposed operations after conflict
handling. The independent validator first validates/replays every candidate's
operations, then derives the complete expected batch inventory directly from the
embedded discovery and those validated final TRANSFER_ESPN_ALIAS operations,
without calling the builder or trusting submitted preservation populations.
Every recorded alias belongs to exactly one of unchanged/transferred; populations
are disjoint and exhaust the recorded inventory. No BLOCK, routed or NO_OP
candidate contributes a transfer. Historical GSIS ownership is never transferred.
Missing, overlapping, unknown, duplicated or operation-inconsistent preservation
entries, or missing existing players, raise INVALID_PLAN even after correct
rehashing. Candidate processing order does not change preservation populations.
Discovery still binds array order in its own fingerprint; that algorithm is not
rewritten to force plan equality for differently hashed discovery inputs.

This is a bounded clarification of the unpublished Planner V1 output schema;
contract/planner identifiers remain V1. Older unpublished plans without the new
fields are rejected and must be regenerated from accepted discovery. New fields
participate fully in plan_fingerprint. Discovery report schemas and all discovery
fingerprint algorithms remain unchanged. All unrelated database ownership outside
this scoped offline inventory must independently be preserved by any future
authorized apply.

Expected mutation counts have exactly canonical_players_created,
gsis_links_inserted, espn_ownership_transfers, canonical_players_deleted,
alias_rows_deleted, historical_gsis_transfers and raw_records_modified. All are
nonnegative integers derived from operations; the last four are always zero.
Candidate deltas reconcile to batch totals after conflicts are blocked.

Counts contain discovery (unchanged scope-wide counters), selected_candidates,
proposed_mutating_candidates, non_mutating_candidates (NO_OP + routing),
blocked_candidates, actions (all five action counts), source_appearances_affected
(only proposed mutations) and scope_unresolved_source_rows (current discovery
unmapped rows, not a claim that proposals already resolved anything). Selected
count equals mutating + non-mutating + blocked.

Batch status contains planning_status (BLOCKED / REVIEW_REQUIRED / NON_MUTATING),
complete_mutation_batch_eligible (true only with at least one proposed mutation
and no blocked candidates) and operationally_authorized=false. Any blocked
candidate prevents complete batch eligibility, while unaffected individual
proposals remain visible for review. No partial execution is authorized. Routing
does not create an ordinary synchronization plan or imply completed remediation.

Diagnostics are `{discovery: [original source diagnostics], planner: [conflicts]}`.
Each conflict has code, candidates, shared_owners, shared_aliases and
shared_identifiers (`gsis`/`espn` arrays). Connected candidate components sharing
owners, alias rows or investigated identifiers block every implicated mutation;
there is no iteration-order winner. This covers competing attachments, splits,
ESPN transfers, mixed attach/split proposals and preservation conflicts. Candidate-
bound symbolic references and independent replay reject destination collisions,
fabricated IDs, historical transfers and per-person alias cardinality violations.

| Planner blocker | Meaning |
| --- | --- |
| PLANNER_DISCOVERY_POSITIVE_UNSUPPORTED | Accepted classification/evidence semantics do not reproduce the positive finding |
| PLANNER_DEPENDENCY_UNVERIFIED | Complete supported recorded dependency coverage is absent |
| PLANNER_SCOPE_UNVERIFIED | Source diagnostics, incomplete connected/evidence scope or limits prevent eligibility |
| PLANNER_CROSS_CANDIDATE_CONFLICT | A proposed mutation shares a connected identity/preservation scope with another selected candidate |

These are additive and separate from original discovery blockers. Some conflict
shapes already force BLOCK in the accepted producer; correctly rehashed invented
positives still cannot bypass either the resolver or all-implicated conflict gate.

Integrity verification lists independently_verified checks (discovery_fingerprint,
identity_state_fingerprint, dependency_fingerprint, digest_keyed_references,
matching_pbp_evidence_fingerprints, compact_reference_consistency) and the two
inherited_fingerprints. original_evidence_bytes_reverified,
source_records_reverified, live_database_state_reverified, authenticity_verified
and authorization_verified are false. Plan safety flags database_connections_requested,
database_mutations_requested, identity_writer_lock_requested,
operational_metadata_written, external_network_retrieval, approval_generated,
executable_plan_generated and operationally_authorized are all false.

plan_fingerprint is `digest(plan excluding created_at and plan_fingerprint)`.
The embedded companion lacks only its incidental creation clock. Actual source,
retrieval and alias clocks remain bound. Local CLI input/output paths and display
formatting are not plan fields. Meaningful evidence/ownership/dependency/source/
operation changes change applicable fingerprints; only valid equivalent discovery
content and incidental creation-clock differences yield identical semantic plans.
Standalone validation uses the embedded companion; supplying original discovery
additionally requires an exact semantic binding. Symbolic replay separately checks
operation ordering, before/after ownership, preservation, counts and batch status.

## Offline CLI and limits

```powershell
python scripts/core/plan_player_identity_remediation.py `
    --discovery <local-discovery-report.json> `
    --output <new-plan.json>
```

There are no database, environment, candidate subset, apply, approval or evidence
retrieval arguments. Help needs no configuration. Exit 0 means saved offline
plan, including valid blocked plans; exit 1 means validation/integrity/planning/
persistence failure; exit 2 means invalid CLI arguments. Existing outputs and the
input are preserved using exclusive creation, including racing writers. Failed
delivery is never reported as a saved plan. An OS write failure can leave a partial
new file; it remains unconfirmed and must be inspected before using a new output
path. No database outcome or audit needs recovery because none is attempted.

Input reads are capped at 32 MiB (plus one byte to detect overflow). This is over
300 times the accepted 96,441-byte compact report while bounding memory exposure.
JSON depth is capped at 32, each array at 100,000 entries and total traversal at
2,000,000 nodes. A plan scope is capped at 512 candidates to bound pairwise
conflict checks. The sum of candidate-expanded canonical JSON before-state
player/alias bytes is capped at 16 MiB before constructing repeated symbolic
states/preservation data. Limits fail closed (PLANNER_INPUT_LIMIT where applicable)
instead of silently dropping candidates. These implementation guards are not a
formal operational performance acceptance budget or changes to Discovery V1 limits.

## Archived negative acceptance and resources

All nine files in the supplied cp3363 archive inventory were checksum-verified.
Both archived discovery reports were planned independently, without rerunning
discovery, scanning RAW data or retrieving original external evidence. Their
96,441-byte report inputs yielded equal semantic plans and the CP3.3b.7.1 fingerprint
`1e6eda171563143fae45d7c607d005247fbde6b87b715703d569a0e3be4e1851`.
The previous unpublished fingerprint
`90c627f04fbde5951f6ddba2178c27a97ffcd925eb99130f8a6c29d91a4e1615`
is superseded because the new preservation fields are semantic, not excluded
from hashing. All five original discovery fingerprints remain unchanged.

Reconciliation: 45,782 source rows = 45,714 mapped identified + 17 unmapped
identified + 51 anonymous; 8 pending GSIS and 132 signed-zero compatibility rows.
Both plans retain all eight BLOCK findings, all 17 appearances and original
blockers. All other actions and every proposed mutation count are zero. No
operational readiness or full identity recovery is established.

The accepted historical references remain 24,861 external records, 408,647 PBP
versions, 48 fields, 70 matching occurrences (41 event / 29 derived), 41 matching
versions/plays, seven RAW surfaces and the recorded bounded PostgreSQL proof.
Those are archive references, not production constants or new live validation.

A fresh Windows process with database/network/PlayerStore tripwires measured
0.053549 seconds for loading, planning, validation and saving both archived runs
(excluding interpreter/import startup); serialized plan sizes were 128,024 bytes
each. Process peak working set including imports was 112.871 MiB. These are
observations on this machine, not a formal resource acceptance budget. New local
acceptance outputs reside under ignored worktree tmp/, not in the operational
archive or the commit. Archive content is rechecked after acceptance.

CRD-F012 (Discovery transient peak 8,244.72 MiB) and CRD-F013 (historical PBP scan
408,647 against a 500,000 limit) remain open for profiling and pre-apply review.
The planner does not repeat or redesign those scans.

## QA and remaining obligations

Synthetic acceptance uses the real integrated Discovery V1 orchestration with
migration-faithful SQL-boundary fixtures. It covers attachment, independent splits,
resolved identities, routing, mixed batches, multiple appearances/subsets, legacy
preservation, exact ESPN primary keys/clocks, duplicate full support fingerprints,
unknown coverage, malicious rehashes, conflicts, scalar/schema errors, dangling
references, PBP reconciliation, CLI argument rejection and exclusive persistence.
Database/network/PlayerStore tripwires verify offline behavior.

Original CP3.3b.7 offline gate (166 added planner regression cases; retained):

| Check | Result |
| --- | --- |
| Remediation pytest | 394 passed in 10.21s |
| Synchronization pytest | 104 passed in 0.53s |
| NFLverse ingestion pytest | 189 passed in 1.78s |
| Full pytest | 3,681 passed in 42.98s |
| Ruff check . | All checks passed |
| Focused Ruff format --check | 14 files already formatted |
| Planner CLI help | Exit 0 |
| Unsupported CLI --apply argument | Rejected, exit 2 |
| Git diff --check | Passed |
| Archived acceptance | Both runs: 8 BLOCK, 17 appearances, zero mutation delta; identical semantic plans/fingerprints |
| Original design custody | Exact size/hash and empty staged version preserved; all 15 invariants retained verbatim |
| Archive custody | All 9 inventory checksums verified before and after acceptance |

No tests failed or were skipped in these final gates. Stable failure codes include
INVALID_DISCOVERY, DISCOVERY_FINGERPRINT_MISMATCH, IDENTITY_FINGERPRINT_MISMATCH,
DEPENDENCY_FINGERPRINT_MISMATCH, INVALID_PLAN, PLAN_FINGERPRINT_MISMATCH,
PLANNER_INPUT_LIMIT, PLANNER_INPUT_INVALID, PLANNER_OUTPUT_ALREADY_EXISTS and
PLANNER_OUTPUT_NOT_SAVED. Failure codes are distinct from valid blocked plans.

### CP3.3b.7.1 final contract consistency gate

Added 41 regressions: 20 batch-preservation cases, 15 physical-evidence cases and
6 selected-appearance cases. They include independent splits/attachments, mixed
and conflicting batches, correctly rehashed preservation tampering, reused
physical locations with conflicting fingerprints/projections, legitimate claim
and artifact-ID reuse, era-separated crosswalk IDs, duplicate appearance grains
with adjusted counts, distinct games/players and multiple-season selections.
The prior immutable source-version and observation-membership rejection tests
remain unchanged and passing. Physical/appearance inconsistencies are structural
validation errors, not positive dispositions downgraded or silently repaired.

| Check | Result |
| --- | --- |
| New focused consistency tests | 41 passed |
| Remediation pytest | 435 passed in 11.46s |
| Synchronization pytest | 104 passed in 0.65s |
| NFLverse ingestion pytest | 189 passed in 0.66s |
| Full pytest | 3,722 passed in 43.15s |
| Ruff check . | All checks passed |
| Focused Ruff format --check | 9 changed Python files formatted |
| Planner CLI help / unsupported --apply | Exit 0 / rejected with exit 2 |
| Git diff --check | Passed |
| Archived negative acceptance | Both runs: 8 BLOCK, 17 appearances, zero mutation delta; equal semantic plans and new fingerprint |
| Archive custody | All 9 original checksums verified before and after acceptance |

New structural failure codes are PHYSICAL_EVIDENCE_CONFLICT,
PHYSICAL_CROSSWALK_CONFLICT and DUPLICATE_SOURCE_APPEARANCE. Inconsistent batch
preservation uses INVALID_PLAN. Correct rehashing does not waive these checks.
All existing input, candidate, node/depth and expansion resource bounds remain
unchanged. The global preservation inventory is stored once; complete global
unaffected populations are no longer repeated per candidate. F012/F013 remain
open and are not addressed by this correction. Original draft, staging and stash
remain untouched. No approval, apply, database/network access or CP3.3b.8 work is
introduced; original evidence bytes, authenticity, factual independence, complete
RAW membership and current database ownership remain unverified offline.

PostgreSQL
transactional integration is **NOT EXECUTED** and outside CP3.3b.7. This checkpoint
makes zero operational database connections and mutations. Checksums and synthetic
positives do not establish provider authenticity, factual ownership or fresh
database state. A separately fingerprinted discovery/plan is needed for a smaller
eligible scope; the CLI never silently drops blocked candidates.

Future apply still requires shared identity lock 736241901, READ COMMITTED after
acquisition, exact current-state revalidation, dependency protection/maintenance
window, narrow conditional ESPN update, full batch rollback, atomic successful
audit, audit-backed replay, unaffected ownership preservation and independent
post-apply synchronization. Obsolete RAW crosswalks must never silently recreate
the old association. No partial writer or approval service is included.
