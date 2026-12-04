# PP-03 CP3.3b.6 — Canonical identity remediation discovery V1

Implementation only. Read-only discovery only. No operational identity remediation
executed. No approval generated. No executable remediation plan implemented.

Baseline: main `b0e96603cf0e8b8932310b7c654dc4e77bee9e90` (PR #45), Alembic
head `8ea40b1635c2`. The proposed CP3.3b.5 contract was available locally in the
uncommitted, staged/modified extensionless document
`docs/NFLQuant_PP03_CP3_3b_5_Canonical_Identity_Remediation_Contract_V1`.
It was inspected as a proposed design reference and preserved unchanged; this
checkpoint does not publish it or claim acceptance of the parent contract.
The bounded task requirements govern discovery. CP3.1 and Synchronization V1
remain unchanged, including signed-zero compatibility, hashes and fingerprints.

CP3.3b.6.2 continues from merged PR #46 at main
`628e7393e264d782f56ae4ae94ecded61b61ba1f` (accepted predecessor head
`244786efdf19204c784414900fb9a9ae92e8c252`). It is implemented in the isolated
`feat/player-identity-remediation-coverage-v1` worktree. The original staged draft,
stash and historical artifacts remain untouched. Alembic head is unchanged.

## Components and transaction boundary

`core.players.remediation.discover(engine, *, source_id, selections, candidate_ids,
evidence_manifest)` requires explicit season/run pairs and a nonempty, distinct
GSIS selection. There is no latest-run fallback. It validates local evidence,
then opens exactly one REPEATABLE READ transaction, sets READ ONLY, sets a 15-second
statement timeout and a 2-second lock timeout, and verifies isolation/read-only
settings before business queries. It calls existing `load_inputs` and `build_plan`
within that transaction, retaining all source membership, provenance, signed-zero,
game/team/period and grain checks. Source integrity exceptions are fatal. Global
game/team diagnostics block every selected candidate. Anonymous rows remain scope
reconciliation entries, never identity candidates.

`contracts.py` defines strict evidence structures and safe diagnostic errors;
`evidence.py` verifies local artifacts and structured claims; `repository.py`
owns read queries; `crosswalk.py` builds connected scope; `dependencies.py`
inventories dependencies; `classification.py` produces discovery dispositions;
`discovery.py` assembles the compact report. No module imports or constructs
PlayerStore, calls resolve_player, acquires writer locks, writes metadata or
changes identities. There is no apply, approval, replay or planner interface.

## Exact external evidence manifest

Contract identifiers:

- `player_identity_remediation_evidence_manifest_v1`
- `player_identity_remediation_discovery_v1`
- `player_identity_remediation_resolver_v1`

All objects below require exactly the named keys, without extra authorization
fields. Lists of artifacts and claims may be empty, which leaves applicable
candidates without sufficient evidence. IDs must be unique within each list.

| Object | Required keys |
| --- | --- |
| Manifest | contract_version, review_reference, artifacts, claims, dependency_review |
| Artifact | artifact_id, evidence_category, provider, source_locator, retrieved_at_utc, relative_path, sha256, media_type |
| Claim | claim_id, claim_type, applicable_identifiers, evidence_refs, review_reference, review_status, limitations |
| Evidence reference | artifact_id, record_locator, selected_fields, record_fingerprint |
| applicable_identifiers | gsis, espn (lists of exact strings) |
| Dependency review entry | surface, scope, review_reference, status, limitations |

Review references, providers, locators, scopes and identifiers must be nonblank
strings; no trimming or identifier normalization is performed. GSIS claims may
contain legacy strings; only **new candidate GSIS** require `^00-[0-9]{7}$`.
ESPN strings require positive decimal digits and retain leading zeros.
SHA256 values are lowercase hexadecimal of exactly 64 characters. Retrieval
times must be timezone-aware ISO timestamps and are normalized to UTC.
Artifact categories accepted from external files are E3, E4, E5 and E6; E1/E2/E7
come from verified database observations/crosswalks/current ownership.

Supported media types are `text/csv` and `application/json`. Artifact SHA256 is
over exact file bytes. `record_fingerprint` is
`build_source_record_hash({"value": complete_referenced_record})`. This envelope
uses existing canonical JSON utilities, not a new hashing algorithm. Projection
keys must exist in that record and match both JSON value and Python scalar type.
CSV cells remain strings. Nulls, empty cells and numeric identifiers are never
converted into different identities. A CSV record locator is a one-based **data
record ordinal**, excluding the header (not physical line number). Duplicate or
blank CSV headers, ragged records and malformed quoting are rejected. JSON uses
RFC 6901 pointers (`""` selects the root object); array indexes are canonical
nonnegative decimal strings, with no leading zeros or `-` append syntax. The
selected record must be an object. Duplicate JSON keys, NaN, Infinity and float
overflow are rejected in both manifests and JSON artifacts.

Artifact paths must be relative files beneath the manifest directory. Traversal,
absolute/drive paths, symlinks and reparse points are rejected. The opened file
handle's final path is verified beneath the root, protecting against replacement
of a parent path during opening. Windows uses GetFinalPathNameByHandleW; Linux
uses `/proc/self/fd`. Unsupported handle-path environments fail closed. Only
regular files are read. A per-file 64 MiB bound applies to manifests/artifacts.
Parsing uses the **same in-memory bytes** whose hash was verified. File replacement
after reading cannot substitute parsed evidence. No pickle, Joblib, eval,
executable artifact loading, network extraction or historical artifact conversion
is performed. Historical CSVs/audits are not presumed to meet this contract.

## Mechanically supported claims and trust boundary

Claim types are GSIS_ESPN_PAIR, DISTINCT_PERSONS, ESPN_OWNERSHIP,
CONTRADICTION_RESOLUTION and NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND.
Review status is `reviewed`, `incomplete` or `rejected`; limitations is a list of
nonblank strings. Only reviewed claims with no unresolved limitations and the
following exact record projections can support a disposition:

| Claim | Required structured support |
| --- | --- |
| GSIS_ESPN_PAIR | E3/E4/E5 record with exact `gsis_id` and `espn_id`; one identifier of each kind |
| ESPN_OWNERSHIP | E4/E5 record with the same exact pair; E3 alone is insufficient for split ownership |
| NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND | E4/E5 record for exactly one GSIS with `gsis_id`, `no_additional_identity_conflict_found=true`, `investigation_complete=true` |
| DISTINCT_PERSONS | E5 explicit correction record with historical_gsis_id, pending_gsis_id, distinct_persons=true; applicable GSIS set matches both exactly |
| CONTRADICTION_RESOLUTION | Same E5 fields plus exact espn_id, corrected_gsis_id equal to pending_gsis_id, supersedes_historical_pair=true |

Boolean assertions above require actual JSON booleans, not CSV text or integers.
The split ownership conclusion and distinct-person conclusion must each have a
sufficient supporting underlying record, and those supporting record identities
must differ. Different field projections or claim IDs are not record separation.
This validates the content of explicit reviewed structured assertions; it does
not independently authenticate providers, prove factual correctness, verify the
reviewer's identity, or supply operational authorization. A checksum establishes
content integrity only. Complex narrative investigations, names/positions/teams/
college alone, incomplete claims and unsupported patterns remain blocked. No
fuzzy matching, confidence score or automatic provider adjudication exists.

## Canonical ownership and connected crosswalk scope

Investigation seeds selected GSIS, claim identifiers, cited exact GSIS/ESPN pairs
and historical/pending/corrected GSIS projections. It repeatedly reads trusted
weekly and snapshot depth-chart evidence and relevant canonical ownership until
identifier and owner closure stabilizes. Aliases of discovered canonical owners
expand the scope. Thus reverse relationships outside selected player-stat
snapshots, external ESPN-only owners and historical GSIS are included. Identifier
lists use explicitly typed SQLAlchemy string expanding binds, including empties.
Every crosswalk record retains era, RAW ID, run, partition, hash, identifiers and
source clocks, and is revalidated against the existing depth-chart adapter and
run/partition conventions. SQL filters require the same source, succeeded completed
depth_charts runs. Failed/partial runs are excluded, never promoted to trusted
evidence. All contradictory eligible versions are retained, not selected by age.

Limits: 2,048 identifiers, 32 closure iterations, 10,000 records per query and
10,000 accumulated crosswalk/alias records. Exceeding a limit produces an explicit
CROSSWALK_SCOPE_INCOMPLETE blocker; any retained inventory is incomplete, never
reported as a successful full investigation. Canonical ownership includes
player IDs and complete alias inventories with player_external_id, namespace,
external_id, player_id and created_at. Missing canonical owners block discovery
eligibility. Existing legacy GSIS are preserved byte-for-byte.

## Dependency coverage and conservative limits

PostgreSQL catalogs dynamically enumerate FKs, including column arrays, both
schema/table names, constraint name/definition and validation status. The graph
is followed outward from core.player and core.player_external_id so indirect
relationships are not silently omitted. Simple direct FKs to the identity PKs
are counted exactly per affected player or alias, with absent grouped results
reported as zero only after a successful query. Catalog-derived identifiers are
quoted through the PostgreSQL dialect; operator strings never become identifiers.

core.player_external_id → core.player is an identity dependency. The known
canonical statistics, availability and two QB-context surfaces are functional
dependencies. Any alias-row FK is an alias dependency. Newly discovered simple
FKs are still counted but unknown semantics block verification. Missing historical
baseline FKs, unvalidated constraints, unknown relationships, query/permission
failures and RLS uncertainty remain blockers. CP3.3b.6.2 adds a reviewed empty-parent
proof for the actual migration 0024 statistics-version → publication-member
composite FK. Reachable unsupported composites and general indirect row counting
remain blocked; no arbitrary relational graph executor is implemented. Read
savepoints isolate recoverable query failures without changing transaction safety.

V1 conservatively treats any enabled database RLS as unverified visibility and
blocks dependency completeness, including alias consumers in newly discovered
schemas. It does not infer that zero visible rows prove zero physical rows.

Any observed functional or alias dependency blocks verified attachment/split
classification in V1. Identity alias rows are not mistaken for statistics. This
version conservatively blocks on any relevant alias dependency, rather than
attempting future-transfer dependency semantics.

The migration-inspected RAW registry covers:

- raw.nflverse_player_stats_weekly.source_player_id (GSIS, season)
- raw.nflverse_depth_chart_weekly.gsis_id / espn_id (partition season)
- raw.nflverse_depth_chart_snapshot.gsis_id / espn_id (partition season)
- raw.nflverse_injury_report.gsis_id (season)

Each reports coverage, exact matching-row count, seasons, and source/run-eligible
row count separately. These counts cover historical stored RAW semantic versions;
they are not new snapshot memberships or a second hash-validation algorithm.
Eligibility counts here test completed succeeded matching source/dataset runs,
not full per-record validation. Trusted investigated crosswalk records are
separately hash/projection validated. RAW references are evidence, not automatic
canonical functional blockers. Missing/failed columns return UNKNOWN/null, not 0.

**PBP coverage:** the former unconditional UNKNOWN placeholder is replaced by
`nflverse_pbp_player_identifier_surface_v1` inspection. Its explicit 48-field
registry, required-season and type/key coverage checks, run eligibility, exact
matches and resource failures are documented in
[PBP player identifier surface V1](pbp_player_identifier_surface_v1.md).
Only successful actual supported coverage removes the blocker. Missing, failed,
unsupported or incomplete PBP inspection remains UNKNOWN. The adapter and hashes
are unchanged. No operational candidate readiness is claimed.

Non-relational review entries use surfaces repository_consumers,
publication_manifests, model_artifacts, prediction_artifacts, serialized_references,
identifier_caches and external_consumers. Status is reviewed, not_applicable or
unresolved, with explicit textual scope/review reference and limitations. Missing,
unknown or unresolved surfaces and nonempty limitations block eligibility.
Declared review is evidence of a scoped review, not proof of system-wide
exhaustiveness. External consumers are not claimed to have been independently
inspected; no arbitrary artifact deserialization is attempted.

## Classification and report

Dispositions are NO_OP, ROUTE_TO_SYNCHRONIZATION,
POTENTIAL_ATTACH_VERIFIED_GSIS, POTENTIAL_SPLIT_MISLINKED_IDENTITY and BLOCK.
Supported evidence patterns produce potential discovery states only. Onboarding
requires supported no-additional-conflict evidence and reports residual duplicate
risk. Attachment requires valid unmapped GSIS, one existing ESPN owner, no other
GSIS alias, exact supported linkage and passing dependencies. Split additionally
requires one preserved historical GSIS, separately supported distinct-person and
ESPN-ownership claims, and an exact supported authoritative correction for the
historical pair. Extra contradictory pairs, aliases or owners remain blocked.
Already-assigned compatible supported ownership can be NO_OP. Invalid candidates,
source/global conflicts, unconfirmed links, unknown dependencies and unsupported
evidence never receive a ready disposition. All candidates require operator review
and set operationally_authorized=false. No executable mutation targets or approval
objects are emitted.

Report contract includes scope-wide reconciliation independently of the selected
subset: source_rows = mapped_identified_rows + unmapped_identified_rows +
anonymous_rows. It retains signed-zero counts and total pending identities.
Candidate source refs contain only RAW ID, observation run, original hash, game,
season/week and observed clock. No full RAW payloads or unrelated source rows are
exported. Crosswalk, canonical alias, and external reference inventories are
deduplicated and linked by IDs/hashes, not repeatedly embedded per candidate.
Candidate findings retain complete blockers. Successful exit with BLOCK findings
does not imply remediation eligibility or authorization.

Claim references in the report are hashes resolving to the deduplicated external
record-reference inventory. Relational dependency definitions carry dependency_id
hashes; each candidate lists the applicable relational_refs and a coverage pointer.
This avoids repeating projections or dependency definitions across candidates.

Fingerprint helper `digest(value)` uses existing
build_source_record_hash({"value": value}). Source snapshot fingerprint is the
unchanged Synchronization V1 snapshot fingerprint over exact selections,
membership and source/crosswalk/game/team provenance. External fingerprint covers
normalized manifest contract/review, artifact metadata/content hashes/retrieval
clocks (excluding local relative paths), claims/references and dependency reviews.
The external fingerprint additionally includes system-derived record identities,
mandatory identity projections and complete/incomplete artifact coverage metadata.
Identity fingerprint covers relevant players and complete aliases. Dependency
fingerprint covers definitions/counts/coverage/reviews and RAW reference results.
Discovery fingerprint covers the entire normalized report except created_at and
the fingerprint itself, including extended crosswalk scope, classifications and
all diagnostics. Arrays are canonically sorted where order is not semantic.
Absolute local paths, file mtimes and elapsed durations are absent. Retrieval and
source clocks remain provenance. These hashes are not executable-plan or approval
references.

Stable diagnostics are defined in contracts.DIAGNOSTICS and include
SOURCE_INTEGRITY_FAILURE, INVALID_IDENTIFIER, EVIDENCE_MISSING,
EVIDENCE_HASH_MISMATCH, EVIDENCE_RECORD_NOT_FOUND, EVIDENCE_PROJECTION_MISMATCH,
EVIDENCE_CLAIM_UNSUPPORTED, EVIDENCE_CONTRADICTION, IDENTITY_LINK_UNCONFIRMED,
ESPN_OWNERSHIP_UNCONFIRMED, HISTORICAL_IDENTITY_UNVERIFIED,
PENDING_GSIS_ALREADY_ASSIGNED, EXISTING_OWNER_MISMATCH, CANONICAL_ALIAS_CONFLICT,
FUNCTIONAL_DEPENDENCY_EXISTS, ALIAS_DEPENDENCY_EXISTS, DEPENDENCY_SCOPE_UNKNOWN,
UNSUPPORTED_DEPENDENCY_STRUCTURE, CROSSWALK_SCOPE_INCOMPLETE and
UNSUPPORTED_REMEDIATION. Unresolved coverage entries further identify the exact
surface/constraint, including query_failed, unknown_semantics and baseline_fk_missing.

## Synthetic invocation and manifest example

```powershell
python scripts/core/discover_player_identity_remediation.py `
  --source-id 99 --selection 2030:9001 --gsis 00-9999999 `
  --evidence-manifest synthetic/manifest.json --output synthetic/discovery.json
```

Minimal valid manifest with **no evidence supporting a candidate**, for illustrating
the exact top-level structure only:

```json
{
  "contract_version": "player_identity_remediation_evidence_manifest_v1",
  "review_reference": "SYNTHETIC-NOT-AN-APPROVAL",
  "artifacts": [],
  "claims": [],
  "dependency_review": []
}
```

Synthetic referenced JSON record: `{"gsis_id":"00-9999999","espn_id":"999999"}`.
It can support a reviewed exact-pair claim only after its local artifact SHA256,
record fingerprint, locator, field projection and provenance are supplied using
the schema above. Tests build complete synthetic manifests; no operational
evidence or approval manifests are generated.

Required CLI options: --source-id, repeated --selection SEASON:RUN, --gsis one or
more distinct candidates, --evidence-manifest. Only --output is optional. No apply,
approval, force, ignore, latest or automatic-remediation flags exist; abbreviation
is disabled. With --output, exclusive file creation refuses existing files,
including artifacts/manifests and symlinks; parent directories are not implicitly
created. The report is written once and a concise summary identifies blocked
candidates/reasons. Persistence failure is separate from discovery failure; a
partial new file may remain after an I/O failure and is never claimed saved.
Without --output, successful stdout is JSON only; sanitized errors use stderr.
Exit 0 means completed discovery, 1 means evidence/integrity/database/output
failure, and 2 means argument error. Engines are disposed before file output.

## PP-03 CP3.3b.6.1 — Evidence semantics hardening

The following records the predecessor checkpoint. CP3.3b.6.2 below supersedes its
scan/retention limits and strengthens its record-independence requirements.

CRD-F001: split support is directional. For the actual selected candidate G,
historical GSIS H on the canonical owner, and investigated ESPN E, every relevant
correction must name historical_gsis_id=H, pending_gsis_id=G,
corrected_gsis_id=G and espn_id=E, with H distinct from G. An otherwise valid
correction in the reverse direction cannot support this split. Distinct-person
records must also match H/G roles; if they carry correction or ESPN fields those
must agree too. A pure distinct-person record need not assert ESPN ownership,
which still requires separate support. Any incompatible correction in the relevant
verified collection remains in the inventory and contributes an
EVIDENCE_CONTRADICTION blocker, including uncited or selectively projected records.
Multiple individually supported claims do not override combined directional
inconsistency. No provider-conflict adjudication or newest-record selection occurs.

CRD-F002: four different identities must not be conflated:

- Artifact content identity is SHA256 of verified bytes, independent of filename,
  local path, artifact_id or declared provider.
- Evidence reference identity remains digest(reference), including the reviewed
  selected_fields. Existing external_evidence_refs keep that meaning.
- Evidence record identity is digest of {artifact_sha256, canonical_locator,
  record_fingerprint}. canonical_locator is {csv_data_record: one-based ordinal}
  or {json_pointer: validated pointer}. The fingerprint covers the complete record.
  selected_fields, artifact_id, paths and claim IDs are excluded. Identical copies
  under different paths/IDs therefore cannot manufacture separate records.
- Provider authenticity and factual independence are not proven by any of these
  hashes. Different valid record locators establish mechanical record separation
  only. Review claims with unresolved provider-independence limitations remain
  unsupported and block verification.

Both split conclusions must be individually supported by different record
identities. Only records actually sufficient for each conclusion participate;
adding unrelated references cannot establish separation. Reusing one record
through different projections or claim IDs does not satisfy the requirement.

CRD-F003: the loader retains reviewed selected_fields, but also derives mandatory
identity semantics from the same verified bytes and complete referenced record.
The system projection contains the five exact identifier fields gsis_id, espn_id,
historical_gsis_id, pending_gsis_id and corrected_gsis_id when present, plus the
four supported Boolean assertion fields. identifier_states explicitly distinguishes
MISSING, NULL, EMPTY, VALUE and INVALID for every identifier field. Missing/null/
empty values never become graph nodes; strings retain exact spelling and leading
zeros. Non-string identifiers and invalid ESPN values make coverage incomplete.
Arbitrary descriptive fields and narrative text are never inferred as mappings.

Supported collection layouts are flat CSV data records, a top-level JSON array of
objects, or a single top-level JSON identity object. Pair records declare gsis_id
and espn_id. JSON records must contain scalar field values; nested objects/arrays
make collection coverage incomplete, even when top-level identity fields exist.
Correction records declare historical_gsis_id and pending_gsis_id;
nonempty historical/pending/corrected fields select correction semantics. A record
with only null/empty optional correction IDs retains pair semantics. Investigation
records declare gsis_id plus the two no-additional-conflict/investigation-complete
assertion fields. Arrays with unsupported records or nested collection wrappers
are not recursively inferred: collection coverage is INCOMPLETE. A cited nested
object can still have verified bytes/reference provenance, but does not establish
whole-artifact coverage. Uncited records in supported collections participate in
exact connected identity investigation, including reverse ESPN and historical
GSIS matches. Database and external scope are expanded to a joint fixed point;
graph connectivity is investigation scope, not a same-person conclusion.
Every cited record's mandatory identifiers are also investigated, even when they
disagree with all identifiers declared by its claim. Claim-to-record context keeps
that contradictory ownership visible in candidate diagnostics, without validating
the claim. GSIS-only distinct-person records retain their historical owner in
candidate scope without manufacturing an ESPN identifier.

Bounds: at most 64 supplied artifacts, 64 MiB per file, 10,000 inspected records
per collection and 10,000 distinct retained record identities across artifacts.
Unsupported layouts, invalid identity semantics and record-budget exhaustion are
explicitly reported with EVIDENCE_SCOPE_INCOMPLETE and block eligibility. If even
a required cited record cannot fit the budget, or the artifact count exceeds its
bound, discovery fails closed with that code rather than producing a complete
report. The combined database/external closure is limited to 32 rounds in addition
to the existing crosswalk bounds. There is no silent successful truncation.

Report compatibility: reference inventory entries add record_identity. The new
identity_records inventory holds deduplicated system projections of relevant and
cited records; external_identity_record_refs links candidates to relevant records.
coverage.external_artifacts contains per-artifact coverage status, total and
inspected counts, content hash and diagnostic. The external evidence fingerprint
now hashes {manifest, identity_records, coverage}; the discovery fingerprint also
covers new report fields. This intentionally invalidates old discovery hashes
without changing Synchronization V1 hashes, global hashing or the meaning of
existing reference IDs. No executable-plan or approval consumer exists yet.

CP3.3b.6.1 left CRD-F004–F006 open. Their bounded completion and the newly specified
CRD-F007/F008 follow below; general indirect traversal and unsupported PBP schemas
still block. Provider authenticity/factual ownership and live PostgreSQL behavior
remain unverified. The CP3.3b.5 draft is not published by these checkpoints.

## PP-03 CP3.3b.6.2 — Dependency and evidence coverage completion

CRD-F004 implements a bounded proof for the reviewed migration 0024 path:
core.player → core.player_game_stats_version →
core.player_game_stats_publication_member. The catalog still discovers all
identity-root-reachable FKs dynamically. Direct counts remain per affected player
and alias across the entire investigated scope, never an unrelated player's count
or a declaration of global table emptiness. Expected direct functional columns
are checked; changed FK shapes remain unknown semantics. Catalog scans are capped
at 512 edges and exceeding that cap blocks verification.

The exact validated fk_pgs_member_version_identity shape references
(player_game_stats_version_id, game_id, player_id, team_id) on the version table.
Its coverage may become PROVEN_UNREACHABLE only when every applicable incoming
path to the version relation has successful, known, validated zero counts and any
alternate incoming path to the member relation also proves scoped zero. Cycles,
self edges, unknown/unsupported paths, unvalidated constraints, changed shapes,
missing baseline FKs, failures and RLS uncertainty prevent this proof. A nonempty
functional parent remains blocking. No member records are migrated, repaired or
attributed. Other unsupported reachable composites remain blocking.

Proof results retain dependency_id, referencing_relation, referenced_relation,
dependency_path, root_identity_scope, supporting_dependency_refs, proof_basis and
limitations alongside the full catalog definition. Coverage statuses distinguish
INSPECTED, PROVEN_UNREACHABLE, UNKNOWN and UNSUPPORTED. Unsupported constraint
diagnostics use schema.table.constraint names, avoiding accidental waivers when
different relations reuse constraint names. Definitions, scoped counts and proof
support all participate in the dependency fingerprint.

CRD-F005 adds the separate reusable PBP surface contract and bounded RAW reader
described in the linked document. It inspects actual stored versions and source
provenance, preserving event versus derived references and version versus play
counts. No statistical event or GSIS/ESPN mapping is inferred. Supported coverage
can pass; unknown keys, types, complex structures, missing seasons/fields, limits
and query failures remain blocking. Run eligibility is not hash verification.

CRD-F006 adds integrated positive tests for ROUTE_TO_SYNCHRONIZATION,
POTENTIAL_ATTACH_VERIFIED_GSIS, POTENTIAL_SPLIT_MISLINKED_IDENTITY and NO_OP.
They execute real source validation, evidence loading, connected crosswalks,
dependency counting/proofs, PBP coverage and classification using SQL-boundary
fixtures with the actual composite shape. No coverage gates or final dispositions
are mocked. Negative scenarios preserve fail-closed behavior. All results still
require operator review and remain operationally_authorized=false.

CRD-F007 separates the resource policies:

| Policy | Limit |
| --- | --- |
| Maximum artifact bytes | 64 MiB per file, at most 64 artifacts |
| Maximum records scanned | 100,000 per admitted collection and distinct scan identities across artifacts |
| Maximum relevant records retained | 10,000 per connected investigation |
| Maximum connected identifiers | 2,048 |
| Maximum external closure iterations | 32 frontier rounds |
| Maximum report evidence records | 10,000, including required citations |

Full admitted artifacts are byte-hash verified and scanned to build exact
identifier indexes. A 25,000-record collection no longer requires prefiltering;
relevant records beyond ordinal 10,000 and uncited reverse matches are inspected.
The internal bounded scan representation/index may exceed report retention size;
unrelated records remain out of candidate inventories. Scanned, matching and
retained counts are distinct. Scope/retention limits produce explicit incomplete
diagnostics; an oversized required report fails closed instead of silently
dropping citations or contradictions. Unsupported layouts still block.

CRD-F008 requires both different record identities and different **complete record
fingerprints** for the two sufficient split conclusions. Identical complete
records at different locators or in differently serialized artifact containers
cannot establish separation. This does not establish provider factual independence.
System assertions explicitly distinguish MISSING, NULL, TRUE, FALSE and MALFORMED.
False distinct-person, correction-supersession or no-additional-conflict evidence
is not ignored; incomplete investigation blocks coverage without proving the
opposite identity conclusion. CSV strings are never authoritative JSON booleans.
Correction assertions without historical/pending person roles remain unconfirmed
coverage, not an inferred same-person or different-person conclusion.

A bounded optional E5 correction field, resolves_record_fingerprints, can list the
exact complete fingerprints of negative records explicitly resolved by that
reviewed correction. This is the only supported structured list within otherwise
flat records; entries must be SHA256 strings. The correction must be supported,
reviewed, role-specific and for the exact historical/pending/ESPN pair. It cannot
waive unrelated negatives, malformed evidence or incomplete investigation. There
is no automatic provider adjudication. Unresolved negative evidence anywhere in
the connected investigation remains a blocker.

Report/fingerprint additions include reachability proofs and paths; PBP registry,
field-state/key/season coverage, occurrence/version/play counters and compact exact
references; assertion states and explicit correction references; and external scan/
retention diagnostics. These additions intentionally change discovery/component
fingerprints. The existing canonical hashing algorithm, RAW hashes and historical
Synchronization V1 fingerprints do not change. No plan or approval consumer exists.

Remaining boundaries: synthetic positive results do not verify historical
candidates. Provider authenticity, factual ownership, exhaustive non-relational
consumer review and real PostgreSQL behavior remain unestablished. General
reachable indirect/composite execution is not added. Source helpers still have
their existing large temporary memory representation; admitted evidence scans
also retain a bounded internal index. No operational discovery, approval, planner
or apply mode is implemented. PostgreSQL integration is NOT EXECUTED.

## Validation and remaining boundaries

Focused tests use synthetic evidence and SQL-boundary fixtures, execute the real
source adapters/plan builder, and inspect PostgreSQL dialect compilation. Safety
tests verify transaction setup, SQL operations, forbidden flags, PlayerStore/network
tripwires, reconciliation, compact scale, and semantic fingerprint changes.
They do not prove live PostgreSQL permissions, concurrency, locking or durability.
PostgreSQL integration: **NOT EXECUTED**; no separately approved disposable
database was provided. Operational historical discovery was not executed.

Existing source helpers still load all selected RAW payloads and core mappings,
and build a large temporary synchronization structure; this checkpoint avoids
exporting that structure but does not redesign its memory/performance behavior.
Closure queries may repeat reads until fixed point; statement/resource limits
bound them. Dependency and non-relational review limitations above remain real
blockers. Identity mappings are not bitemporal and establish no historical
pre-kickoff availability claim. This implementation does not establish the factual
sufficiency of any historical identity investigation.

Final offline validation for CP3.3b.6.2:

| Gate | Result |
| --- | --- |
| Focused remediation tests | 209 passed, no failures or skips |
| Existing synchronization tests | 104 passed, no failures or skips |
| NFLverse ingestion tests | 189 passed, no failures or skips |
| Full repository pytest | 3,496 passed, no failures or skips |
| Ruff lint, entire repository | All checks passed |
| Focused Ruff format | 29 files already formatted |
| CLI --help | Passed, exit 0 |
| Git diff --check | Passed |
| PostgreSQL integration | NOT EXECUTED |
| Alembic heads | 8ea40b1635c2, unchanged; no migration applied |

## Final contract consistency hardening: CRD-F009–CRD-F011

CRD-F009 evaluates investigation assertions across relevant identity records in
the candidate's connected scope. A directional correction or distinct-person
record need not repeat a direct gsis_id. An explicit JSON Boolean
investigation_complete=false produces EVIDENCE_SCOPE_INCOMPLETE, including on
uncited relevant records. Positive ownership/correction claims and exact negative
record resolutions cannot waive incomplete investigation. MISSING, NULL, FALSE,
TRUE and MALFORMED remain distinct; CSV Boolean-looking strings are malformed,
not authoritative Booleans. Null/malformed assertions remain incomplete. Relevant
no_additional_identity_conflict_found=false remains EVIDENCE_CONTRADICTION unless
resolved by the supported reviewed exact historical/pending/ESPN correction and
full negative-record fingerprint. Assertions outside the connected scope are
not applied to the candidate. Valid complete corrections remain eligible.

CRD-F010 separates global PBP scan counts (raw_versions_inspected,
eligible_run_versions, noneligible_run_versions) from matching-scope counts:
matching_eligible_raw_versions, matching_noneligible_raw_versions,
matching_eligible_field_occurrences and matching_noneligible_field_occurrences.
Version populations use distinct RAW IDs; multiple matching fields count once
per version. On complete inspection, eligible_evidence_rows is exactly
matching_eligible_raw_versions. Global inspected, matching-version and matching-
occurrence populations each reconcile to their eligible/noneligible partitions.
Matching versions are subsets of their corresponding inspected populations.
Incomplete inspection remains UNKNOWN with counts_complete=false, explicitly
partial counters and null matching_rows/eligible_evidence_rows.

Each matching source reference now includes run_eligible from the existing
verified run predicate; missing/nonqualifying runs are noneligible diagnostic
references, never promoted to ownership evidence. Run eligibility is separate
from per-record hash verification. Per-reference eligibility participates in
matching_evidence_fingerprint and dependency/discovery fingerprints: swapping
eligibility between matching versions changes fingerprints even with equal
aggregate counts. These report additions intentionally change those discovery
fingerprints; global source hashing and historical Synchronization V1
fingerprints are unchanged.

CRD-F011 corrects the supplied historical CP3.3b.6.2A attribution reference to
pending_gsis_field_occurrences=70, pending_event_field_occurrences=41 and
pending_derived_field_occurrences=29. The prior 40/30 split was a manual
consolidation discrepancy. These remain historical documentation references,
not production constants or a new operational audit. Historical artifacts and
RAW records were not modified.

Regression coverage includes pair/directional/distinct-person incompleteness,
uncited negatives, positive claims and exact resolutions that cannot waive it,
explicit assertion states, exact negative-conflict resolution and unrelated
scope isolation. Integrated discovery verifies directional incompleteness yields
BLOCK with EVIDENCE_SCOPE_INCOMPLETE. PBP cases cover unrelated eligible rows,
eligible/noneligible/missing-run matches, multiple fields/versions per play,
zero eligible matches, partial scan counters, full count reconciliation and
same-count eligibility swaps through discovery fingerprints.

Final consistency-hardening offline validation (19 added regression cases):

| Gate | Result |
| --- | --- |
| Focused remediation tests | 228 passed, no failures or skips |
| Existing synchronization tests | 104 passed, no failures or skips |
| NFLverse ingestion tests | 189 passed, no failures or skips |
| Full repository pytest | 3,515 passed, no failures or skips |
| Ruff lint, entire repository | All checks passed |
| Focused Ruff format | 5 changed Python files already formatted |
| Discovery CLI --help | Passed, exit 0 |
| Git diff --check | Passed |
| PostgreSQL integration | NOT EXECUTED |

PostgreSQL integration: **NOT EXECUTED**; no separately authorized disposable
database was used. No historical operational discovery, operational write,
identity mutation, approval processing, migration or apply mode was executed.
Synthetic validation does not establish operational candidate readiness, source
authenticity or factual ownership. Existing read-only transactions, bounded
reachability, the 48-field registry and resource limits remain unchanged.

Next checkpoint: **PP-03 CP3.3b.7 — Deterministic Canonical Identity Remediation
Planner V1**. It is not implemented here. Future transactional apply requires
separate contracts, authorization and PostgreSQL integration testing.
