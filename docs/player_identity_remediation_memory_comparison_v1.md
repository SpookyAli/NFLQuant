# Comparative Memory Benchmark Harness V1 - MEM-02B

Status: MEM-02B.1 accepted offline (REC-07 PASS); publication preparation only. No PostgreSQL integration,
real comparative benchmark, operational apply, commit, push or PR is authorized by this record.

> The reviewed MEM-02B record below is retained for custody. The MEM-02B.1 section at the end
> supersedes its comparative schemas, standalone-run interface and path-list comparison interface.
> Historical results and earlier synthetic receipts are not rewritten.

## Identity and preserved prerequisite

Repository SpookyAli/NFLQuant. Branch feat/player-identity-remediation-memory-optimization-v1;
worktree D:\PycharmProjects\NFLQuant\tmp\pp03-memory-optimization-v1; unchanged HEAD
5237d85045a4138764ed06fc67b3eaa6aa67ca26. Historical measurement implementation remains
575ce5ed7d464fc4632a3301f65b325ecbe9e644.

MEM-02A production source is frozen, not modified by this checkpoint:

| Binding | Value |
| --- | --- |
| Path | src/nfl_quant/core/players/synchronization/source.py |
| Original SHA256 | b143b823d8d9455c83c2e984ec6e8d21fa66db330c92ac578feaf9ff44fce9d9 |
| Original Git blob | c730ad1484fb2525ec8779137264c3af25cdf4f9 |
| Candidate raw SHA256 | d72ce0def02c61e04163af96afbf7d6ebf6ce3ff39bcf9d7b5d375b139283c28 |
| Exact reviewed patch SHA256 | 1feba67c088d08e9223ae12f78508d276c5abc533de9464bf1f6b499e3ba3eb2 |
| Independent review ZIP SHA256 | 451579e998b5811ff8c90bc9d3a47022031deeb11900fb179df3c849298dde5d |

The new package is src/nfl_quant/diagnostics/remediation_memory_comparison/. It contains
__init__.py, contracts.py, bindings.py, proxy.py, instrumentation.py, synthetic.py,
supervisor.py, worker.py, receipts.py and cli.py. The sole new CLI is
scripts/diagnostics/benchmark_player_identity_remediation_memory.py. Tests live separately
under tests/diagnostics/remediation_memory_comparison/. No module is added inside the legacy
remediation_profiling package and none of its source bytes are edited.

Contracts: remediation_memory_comparison_v1 and
remediation_memory_comparison_manifest_v1. Inner measurement_status uses the accepted legacy
monitor's profiling_run_v1_1 observations; it is not the authoritative comparison receipt.

## Closed manifest and checkout binding

Manifest keys: contract, purpose, mode, settings_root, arms, archives, scope, environment, limits, protocol,
permitted_delta, synthetic_fixture. Purpose is exactly synthetic or live; mode is minimal
or detailed. Unknown fields/modes and ambiguous/duplicate/nonfinite JSON are rejected.

Each original/candidate arm binds:

- Canonical independent Git checkout root, actual execution HEAD/tree.
- Exact production commit/tree and baseline tree; original production is the accepted base.
- Exact comparative diagnostic commit/tree.
- Full production and diagnostic inventories: sorted paths, raw bytes, raw SHA256 and
  LF-normalized Git blob identities. Raw checkout identity is checked independently of EOL
  normalization; normalization is not a substitute for raw receipt hashes.

Production inventory is every tracked src/nfl_quant file except diagnostics, plus audited
synchronization/discovery CLI entrypoints and pyproject.toml (231 entries at this baseline). Filesystem population
must match the immutable Git inventory. Only the exact accepted source.py change is permitted.
The candidate raw SHA256 is pinned and its Git diff against the baseline must independently
match the reviewed patch SHA256. All other production Git contents must match the baseline.

Diagnostic inventory binds the complete separate comparison package, legacy modules,
diagnostic package support files and both CLI entrypoints. Unknown files are rejected.
Both arms must have identical diagnostic Git contents; raw EOL differences are separately
bound. Legacy package population/content is checked against the accepted Git source.

Commit labels are not trusted: Git commit/tree/blob data and actual checkout files are
independently read and checked. Git replacement objects are disabled for identity reads.
Import origins are checked before workload and at worker finalization, with mandatory source,
plan, discovery and hashing origins. No arbitrary worker, callback, SQL, file-list or trust-
bypass option exists. A manifest is content binding/operator assertion, not authentication.

Synthetic fixtures explicitly permit unresolved candidate/diagnostic commit identities;
those manifests can never enable live mode. They bind the actual reviewed original/candidate
bytes and independent namespaces/checkouts. No live execution manifest has been finalized
in MEM-02B; current production/diagnostic changes are uncommitted.

The manifest additionally binds the canonical settings root, exact environment/dependencies, scope/filter, historical
archives, measurement mode, resource guards and the preregistered six-measurement protocol.
Settings-root binding does not read or serialize credentials/configuration. Python/platform
and installed SQLAlchemy, psycopg, pydantic, pydantic-settings, nflreadpy, numpy,
scikit-learn and joblib versions are recorded using distribution metadata.
Offline operations use active engine/connection/PlayerStore/network tripwires. Source-byte
verification precedes worker workload imports; only after byte checks do archive validators
import accepted production validation utilities under their no-database guards.

## SQL and result contracts

Reuse the unchanged legacy Queries allowlist, protection controls and dynamic FK query
recognition. Before business queries require READ ONLY, statement_timeout 15s, lock_timeout
2s, and successful SHOW read-only/isolation verification; live engine is PostgreSQL/psycopg
with REPEATABLE READ/read-only session settings.

Only four initial queries inside LOAD are eligible for candidate options, in exact order:
weekly direct, snapshot direct, weekly reverse, snapshot reverse. Require the actual existing
statement object, source ID and parameter shape. Direct ESPN must be empty; GSIS seed
fingerprint is stable across all four queries and both reverse ESPN seed fingerprints match.
Phase attribution uses ordinal/era, not nonempty ESPN. No full identifier lists are retained
for instrumentation: only small counts/digests. Unrelated options, unknown/mutating/unprotected
SQL, wrong era/order/phase, extra queries and altered batch values fail fatally, without fallback.
Closure queries retain their accepted legacy fetch/cap behavior after the four initial queries.

Original arm permits the original all() path. Candidate forwards only exactly
{stream_results: true, max_row_buffer: 2000} through SQLAlchemy. It exposes the actual public
result.cursor, mappings, fetchmany(2000), close and closed state. Live cursor identity is not
substituted. The frozen production helper enforces named ServerCursor/non-withhold/open state.
Synthetic Mock-spec ServerCursor observations are explicitly test fixtures, never live proof.

Candidate unbounded consumption, over-bound fetches and wrong cursor observations fail the
retrieval gate. Cancellation is checked before every bounded fetch, while cleanup remains
permitted after cancellation. Checks do not interrupt a blocked driver command: accepted SQL
timeouts and parent containment still apply. Source.py retains lifecycle/primary-error
ownership; the observer records cleanup failures/notes without repairing them into PASS.
For the original buffered control, detachment alone is not treated as observed successful
cursor closure if the captured public cursor remains open.

Per-query metrics are a fixed four-record population: arm, era, phase, logical count,
execute/open envelope, fetch calls/size bounds, returned-size histogram, nonempty fetches,
terminal exhaustion, rows consumed, close attempts/outcome, cursor kind/name-presence/
non-withhold and failure code. Returned-count histogram has at most 2001 bounded keys.
No cursor name, RAW row, batch or full plan is retained merely for diagnostics. These are
application query/fetch observations, not wire-command counts or exact driver-buffer bytes.

## Comparable timing and existing fingerprint observation

Both arms run the same reviewed comparative mode. Legacy minimal instrumentation still
provides LOAD, DISCOVERY and PBP batch measurements. The new observer always captures existing
snapshot_fingerprint and plan_fingerprint at build_plan return, even in minimal mode, plus
small source/candidate counts. It performs no additional full-plan hash or RAW serialization,
and stores no plan copy. Detailed mode reuses legacy reversible stage wrappers.

Initial-depth acquisition is explicitly the interval from first depth execute through final
RAW validation/compact projection, ending before GAMES execution. This common boundary includes
application evidence processing in both arms. Execute and fetch envelopes remain separate;
lower execute time alone is never accepted as an improvement.

Legacy S19 remains unchanged: nested inclusive aggregation can exceed elapsed PBP runtime.
Independent PBP batch envelopes, not its 413-call inclusive sum, feed runtime acceptance.
Receipts reconcile PBP batch counts/rows/execute/consume with SQL and population counters.

## Monitored worker and read-only safety

A narrowly scoped supervisor dispatches only the hardcoded comparison worker. It reuses the
accepted ContainedProcess, WindowsProcess, SingleFlight and monitor primitives:

1. Verify manifest/arm and, for live mode, complete future review authorization.
2. Acquire the SAME canonical settings-root SingleFlight class/domain as the legacy profiler.
3. Sample initial system memory, create suspended launcher and assign non-inherited Windows
   Job Object with KILL_ON_JOB_CLOSE before resume.
4. Verify private job SHA/token/PID, actual worker membership/native monitoring and initial
   counters before releasing startup barrier.
5. Worker rechecks manifest/arm bytes, input binding and cancellation before workload/engine.
6. Verify native worker AND contained process-tree termination; reconcile all sticky resource
   violations, worker final/last-parent/extrema/optional post-exit observations.
7. Retain lease markers when ownership/termination is uncertain; never auto-steal/remove.

Limits for comparative execution, including protected synthetic workers, are fixed at 900s,
12288 MiB process, 8192 MiB available floor, 100ms sampling and 30s monitored startup. They
are sampled diagnostic guards, not hard OS memory enforcement or performance thresholds.

Future live mode requires a resolved reviewed live manifest plus separate authorization JSON
binding review_id, manifest_digest, arm, ordinal, allow_postgresql=true,
allow_single_arm=true and mem02c_integration_accepted=true. These flags are operator assertions,
not authentication or evidence that MEM-02C has occurred. The checkpoint creates no such
configuration. There is no default live operation, retry, warmup, repetition loop or automatic
launch of another arm. Synthetic QA explicitly invokes individual offline runs.

## Receipt and artifact schemas

A run has manifest.json, preflight.json, parent_outcome.json, custody_final.json, then worker:
worker_result.json, measurement_status.json, memory_samples.json, discovery_report.json,
semantic_comparison.json, semantic_receipt.json, depth_metrics.json, stage_metrics.json,
pbp_batch_metrics.json, sql_summary.json, custody_initial.json and custody_final.json.

The inventory binds all 16 public substantive files; artifact_inventory.json and root
receipt.json are separately sealed to avoid self-hash cycles. Private IPC/fixture paths
are excluded. Only the root inventory/seal are excluded by name; extra public files elsewhere
are not silently ignored. Output creation is exclusive and cannot target frozen archives or
tracked source. Original artifacts and partial/failed runs are preserved.

The receipt binds contract, manifest digest, unique run ID, arm/ordinal/mode/purpose, exact
implementation, finalization elapsed, complete/status/reasons, metrics, semantic observation,
resource reconciliation, inventory SHA256 and its own unkeyed diagnostic fingerprint.
Automatic progression and operational apply are always false.

Verification rechecks manifests/files/archive custody, exact artifact population/bytes,
semantic validation, observed fingerprints/counts, SQL/retrieval accounting, timing boundaries,
parent/worker counter reconciliation and lifecycle fields. It does not trust summary PASS
strings. Final source/artifact verification and substantive I/O precede the last resource
checkpoint; the seal's own write is excluded. Failed/incomplete evidence cannot produce an
eligible COMPLETE receipt. Some early custody failures intentionally leave an unsealed,
non-authoritative output directory.

The complete Discovery report is validated and compared ignoring only created_at, with exact
snapshot/plan/discovery fingerprints and coverage/safety. Full source snapshot/plan bodies
are not reconstructed from compact reports. Complete in-memory equivalence remains the
separate MEM-02A differential gate.

These unkeyed digests establish integrity/consistency, not origin authentication. A privileged
actor who rewrites all consistent artifacts and recomputes all hashes is outside this proof.
Normal artifact modification is detected; recomputed seals over CONTRADICTORY observations
are rejected. Never describe an unsigned receipt as a cryptographic attestation of hardware.

## Deterministic comparison

Exactly six distinct run identities/receipt paths, with ordinals 1-6 in O,C / C,O / O,C order,
one identical manifest/protocol/mode/scope and independently valid arm gates. Missing,
duplicate/reordered/cherry-picked populations or malformed measurements are coded rejections.

For valid receipt populations, failure precedence is custody, resource/lifecycle, retrieval,
semantic mismatch, incomplete protocol; only then evaluate performance. Structural validation
errors carry fixed ContractError reason codes rather than an authoritative comparison.

- Both memory metrics: every C/O <1, median paired C/O <=0.70 AND median C <=0.70*median O.
- Historical absolute reference: native <=5767.61171875 MiB and private <=6123.43046875 MiB;
  report separately. Disagreement with paired conclusion is review-required/inconclusive.
- DISCOVERY and LOAD each: median C/O <=1.10, every pair C/O <=1.15.
- Original DISCOVERY range >10% of its median makes runtime inconclusive.
- PBP divergence is abs(C-O)/((C+O)/2): >10% between arm medians or >15% in any pair makes
  runtime attribution inconclusive. Nonpositive/nonfinite/malformed values are rejected.
- No rounding before threshold decisions, post-hoc threshold change or replacement runs.

Decision statuses: ACCEPTED, INSUFFICIENT_MEMORY, RUNTIME_REGRESSION, INCONCLUSIVE_RUNTIME,
SEMANTIC_MISMATCH, RESOURCE_LIFECYCLE_FAILURE, CUSTODY_FAILURE, RETRIEVAL_FAILURE and
INCOMPLETE_PROTOCOL, with explicit reason codes. Synthetic comparison ALWAYS returns
SYNTHETIC_ONLY with separately labeled criteria_status and production_performance_verified=false.
Even ACCEPTED never authorizes apply or automatically starts MEM-03.

## Post-review freeze/checkout procedure - not executed here

1. Obtain independent review and separate authorization for commits/publication. Record the
   accepted source/patch pins and exact reviewed diagnostic inventory. No commits in MEM-02B.
2. After authorization create the reviewed candidate production commit C and diagnostic commit D;
   C may equal D if reviewed together. Record full 40-character identities/trees.
3. Prepare an original-control commit O from BASE using a NEW temporary Git index/tree,
   grafting ONLY the reviewed comparison package/CLI diagnostic blobs from D. Preserve every
   original production blob and all legacy diagnostics. Any commit-tree operation needs that
   later explicit authorization; do not modify the original index or runtime working files.
4. Create TWO NEW execution clones with core.autocrlf=false. Check out O in the original arm,
   D (or the separately reviewed candidate execution commit) in the candidate arm. Do not
   switch source files in an existing execution tree to change arms. Never copy candidate
   runtime into the preserved profiling worktree. Verify clean status and every raw/blob hash.
5. Bind original production=5237d85, candidate production=C, diagnostics=D, execution heads=O
   and candidate execution head, including independent complete inventories. Actual HEADs
   remain truthful; do not rewrite historical 575ce5e receipts.
6. Use the explicit OFFLINE freeze operation with all resolved commits, both roots, the
   shared canonical settings root, pinned archive roots, mode and a NEW manifest output outside tracked content. The manifest is
   written after commits and is not part of its own source/commit inventory: no self-reference.
7. Re-run offline preflight/receipt/semantic tests and complete MEM-02C on approved disposable
   PostgreSQL. Only later obtain a separate full authorization configuration for each single
   live arm/ordinal. Do not execute live commands as a consequence of freezing a manifest.

CLI operations: freeze, preflight, synthetic (one arm/ordinal), verify, compare (six receipts),
and measure (future authorized single live arm). There is no generic module/SQL/skip-provenance
switch. Current synthetic working-tree manifests intentionally cannot pass live validation.

The future offline freeze invocation, after the seven preparation/review steps above,
is exactly the following shape; variables must contain the newly verified absolute paths
and resolved full commit IDs. This is a runbook, NOT a command executed in MEM-02B:

```powershell
& $qaPython "$candidateRoot/scripts/diagnostics/benchmark_player_identity_remediation_memory.py" freeze `
  --original-root $originalRoot --candidate-root $candidateRoot `
  --original-production-commit 5237d85045a4138764ed06fc67b3eaa6aa67ca26 `
  --candidate-production-commit $candidateProductionCommit --diagnostic-commit $diagnosticCommit `
  --historical-root $historicalRoot --acceptance-root $acceptanceRoot `
  --settings-root $canonicalSettingsRoot --mode minimal --output $newManifestPath
```

Use the reviewed interpreter/environment with nfl_quant importable from the candidate
checkout; originalRoot and candidateRoot refer to the TWO NEW clones, not preserved worktrees.
The newManifestPath must not already exist. No measurement command follows automatically.

## Remaining boundary

Real server-side buffering, remote portal cleanup, PostgreSQL transaction/timeout behavior,
actual hardware/caches and live memory/runtime improvements remain unverified. MEM-02C
requires separate disposable-target authorization; no database was created or contacted here.
CRD-F012/F013 remain OPEN; MEM-03 is a separate decision after comparative measurement review.

## Offline QA evidence

Synthetic measurements are NOT production resource measurements. Final protected results:

| Suite | Result |
| --- | --- |
| New comparative contracts, proxies, semantics, custody, acceptance and lifecycle | 134 passed in 83.43s |
| Original-bound legacy profiler, newly executed | 126 passed in 13.24s |
| Frozen MEM-02A focused differential/retrieval/materialization | 77 passed in 1.25s |
| Synchronization (includes those 77) | 181 passed in 1.65s |
| Remediation | 711 passed in 27.02s |
| NFLverse ingestion | 189 passed in 0.67s |
| Scoped Ruff lint | All checks passed |
| Scoped Ruff format | 18 files already formatted |
| Tracked and new-file whitespace/diff checks | Passed |

New test files: __init__.py, conftest.py, test_acceptance.py, test_bindings.py,
test_proxy.py, test_receipts.py and test_worker_lifecycle.py. Together with ten new
package modules, one new CLI, this new document and the existing design document update,
MEM-02B changes exactly 20 files (19 new, one preexisting untracked document modified).
Existing MEM-02A working changes remain separate and unchanged.

All suites used the root virtualenv Python and the existing ignored protected launcher
tmp/run_mem02a_offline_pytest.py. It blocks engine construction, SQLAlchemy/psycopg
connections and socket retrieval. Comparative workers independently use no_database guards
and synthetic progressive fixtures under real Windows containment/native monitoring.
No unclassified full suite, real SQL execution or live profiling was run.

From the candidate worktree, the exact commands were:

```powershell
$qaPython = 'D:\PycharmProjects\NFLQuant\.venv\Scripts\python.exe'
& $qaPython tmp/run_mem02a_offline_pytest.py -q tests/diagnostics/remediation_memory_comparison -x --tb=short
& $qaPython tmp/run_mem02a_offline_pytest.py -q tests/core/players/synchronization/test_depth_retrieval.py tests/core/players/synchronization/test_depth_materialization.py tests/core/players/synchronization/test_depth_semantic_equivalence.py --tb=short
& $qaPython tmp/run_mem02a_offline_pytest.py -q tests/core/players/synchronization --tb=short
& $qaPython tmp/run_mem02a_offline_pytest.py -q tests/core/players/remediation --tb=short
& $qaPython tmp/run_mem02a_offline_pytest.py -q tests/ingestion/nflverse --tb=short
& $qaPython -m ruff check src/nfl_quant/diagnostics/remediation_memory_comparison scripts/diagnostics/benchmark_player_identity_remediation_memory.py tests/diagnostics/remediation_memory_comparison --output-format concise
& $qaPython -m ruff format --check src/nfl_quant/diagnostics/remediation_memory_comparison scripts/diagnostics/benchmark_player_identity_remediation_memory.py tests/diagnostics/remediation_memory_comparison
git diff --check
```

Legacy QA cwd was the NEW disposable local clone
D:\PycharmProjects\NFLQuant\tmp\pp03-memory-optimization-v1\tmp\mem02b-original-control.
It was created from the local repository with core.autocrlf=false and detached at BASE,
without switching any preserved worktree. The tests copy only the new diagnostic package/CLI
there. Its original source hash remains b143b823... and no tracked original production file
is modified after synthetic negative tests restore their fixtures. The exact legacy command:

```powershell
& 'D:\PycharmProjects\NFLQuant\.venv\Scripts\python.exe' 'D:\PycharmProjects\NFLQuant\tmp\pp03-memory-optimization-v1\tmp\run_mem02a_offline_pytest.py' -q tests/diagnostics/remediation_profiling --tb=short
```

The new tests require this disposable original-control clone and the two pinned local
acceptance archives. They are deliberately archive-bound local diagnostic tests; a fresh
checkout without those inputs is not a self-contained integration environment.

The final comparative run includes six individually dispatched synthetic runs in O,C / C,O /
O,C order. Tests cover exact original Git-source execution, minimal/detailed fingerprint
observation, empty/1999/2000/2001/4000/4001 populations, empty reverse seeds, cursor/close/fetch
faults and cancellation, actual source population changes, job-mode/barrier rejection,
cross-harness lease contention, sticky resource faults and independently recomputed receipts.
Malformed and re-sealed contradictory observations fail instead of trusting summary strings.

Intermediate QA: an earlier 12-test receipt run had 11 passes and one failed negative test.
The test changed a nonmaximum private-byte sample by one byte, which did not contradict its
extrema after re-sealing. The corrected test exceeds the recorded extrema, testing the actual
consistency guarantee. A subsequent 123-test comparative run passed before final hardening
expanded the population to 134. Ruff initially reported formatting/import issues during
implementation; these were corrected. Final pytest outputs contain no warnings. Git emits
LF-to-CRLF notices for four existing frozen MEM-02A working files; no bytes were rewritten.
The historical joblib Windows physical-core warning is not evidence from these new runs.

Custody verification compared the pre-checkpoint snapshot: all 206 evidence/QA artifacts
retain their sizes/SHA256; all eight frozen MEM-02A file/patch hashes and review ZIP match;
24 legacy profiler/CLI/test Git contents match the accepted base. The original checkout,
its exact index bytes, 46,417-byte canonical draft, stash, and four other preserved worktrees
retain their HEAD/branch/status/index values. The memory worktree HEAD remains BASE and its
cached diff is empty. No new commit, stage, push, PR, schema/configuration change or historical
receipt rewrite occurred. Ignored new QA outputs and the disposable clone are retained.

MEM-02C must separately verify real PostgreSQL/psycopg buffering, named portal lifecycle,
cleanup/error/cancellation behavior and read-only transaction/timeout enforcement against an
explicitly authorized disposable target. Independent review and resolved production/diagnostic/
execution commits, new immutable manifests and separate single-arm live authorizations remain
prerequisites to any real comparative measurement. No measured production improvement or
closure of CRD-F012/F013 is asserted.


## MEM-02B.1 integrity hardening - current normative contract

The reviewed MEM-02B ZIP is tmp/mem02b-review-58955b822c5c4f5d977b92603ee5835a.zip,
SHA256 7f67a8d552389c9cf544dccbfd1245ea7e617d4727306acf570f5948709c1230. All 22
exported files were verified against its inventory, archive bytes and current checkout BEFORE
editing. This checkpoint changes diagnostics/tests/documentation only. Original/candidate source,
MEM-02A tests, production patch/review ZIP, legacy profiler and all 206 evidence files remain frozen.

### Finding resolution and schema versions

| Finding | Bounded correction |
| --- | --- |
| MEM-BF001 | Registered campaigns, exclusive ownership/reservations, append-only attempts/terminals, predecessor and recorded-clock verification; compare consumes the campaign |
| MEM-BF002 | Strict PIDs/sample identity/retry, worker/monitor/actual semantics, outcome/progression/parent consistency; identical seal/verify final resource reconstruction |
| MEM-BF003 | Ordinary original cursor vs named candidate ServerCursor, persisted seed digests/counts and depth population receipt, SQL/stage/validated PBP coverage reconciliation, cross-arm population equality |
| MEM-BF004 | Reviewed manifest/campaign identity, exact authorization digest, public receipt, implementation-bound integration evidence reference, parent and worker origin checks, exclusive protected outputs |
| MEM-BF005 | Resolved interpreter/hash, platform/architecture/dependencies, CPU/memory identity, attempt physical/virtual availability and clocks, explicit unavailable/cache/database boundaries |

Current manifest: remediation_memory_comparison_manifest_v1_1.
Current receipt/comparison: remediation_memory_comparison_v1_1.
Campaign: remediation_memory_comparison_campaign_v1.
Attempt: remediation_memory_comparison_attempt_v1.
Protocol: memory_comparison_six_arm_v1 (unchanged O,C / C,O / O,C).
Authorization: remediation_memory_comparison_authorization_v1.
Review: remediation_memory_comparison_review_v1.
Future integration reference: remediation_memory_comparison_integration_acceptance_v1.

Older remediation_memory_comparison_v1 receipts and v1 manifests are explicitly rejected by the
new verifier; earlier synthetic outputs are preserved. profiling_run_v1_1 and all legacy schemas
are unchanged. Accepted performance arithmetic and exact threshold boundaries are unchanged.
Real measurement completion and successful optimization acceptance are distinct output fields:
real_measurements_completed can be true with unsuccessful criteria; production_performance_verified
requires accepted LIVE criteria. Synthetic comparison is always SYNTHETIC_ONLY.

### Campaign state and custody

Creation is explicit and offline: create-campaign --manifest ... --output ... . A campaign binds
its UUID, immutable manifest digest/copy, purpose/mode, fixed protocol/order/guards, sanitized
review identity if live, dedicated canonical output root and creation UTC/monotonic observation.

Each synthetic or future live operation additionally requires --campaign. There is no six-arm
execution command: one invocation can reserve and launch only one exact next ordinal. An optional
--output must equal that reservation's fixed output. Live authorization binds an explicit
--attempt-id; the attempt cannot change after approval. There is no warmup, retry or automatic
progression. compare now accepts --campaign, never six operator-selected receipt paths.

Derived states are:

1. REGISTERED: immutable campaign/manifest exist and no attempt has been reserved.
2. RESERVED/RUNNING: exclusive attempts/NN directory and attempt.json exist; it binds UUID/run ID,
   arm/ordinal, campaign/manifest digest, predecessor attempt/terminal/receipt identities,
   exact run output, authorization and UTC/monotonic start. Exact job SHA/token and accepted
   startup barrier bind the contained worker. No mutable status flag is used as completion proof.
3. TERMINAL_ELIGIBLE: exclusive terminal.json binds that reservation and the independently
   verified COMPLETE receipt, end UTC, end monotonic and observed duration. Only this permits
   explicit reservation of the next ordinal.
4. TERMINAL_BLOCKED: failed, cancelled, drifted, semantically mismatched, resource-violated or
   incomplete evidence is retained. No next ordinal or replacement is accepted.
5. UNCERTAIN: partial/missing terminal, interrupted reservation or stale ownership. Fail closed;
   no automatic cleanup, stale-lock removal, repair or recovery. Later restart needs independent
   disposition and a new explicitly reviewed campaign. Preserve the failed campaign.

An append-only exclusive campaign UUID record under the canonical settings-root
 tmp/_remediation_memory_campaigns domain binds the campaign digest/output root. A reviewed
campaign identity cannot be registered again at another output, and an abandoned registration
is never silently recovered. New disposition requires a new identity/review.

An exclusive _campaign.lock is held across reservation, measurement and terminal publication.
Reservation also requires the actual owning execution context, not merely an existing lock.
The reservation records the owner-token digest; worker startup checks the same owner remains.
Only the verified owning token releases its own marker. The legacy settings-root SingleFlight
lease remains mandatory in live mode and is shared across both harnesses. A separate campaign
lock does not replace that operational isolation domain.

Reservation fully reconstructs prior receipt outcomes under exclusive ownership. Subsequent
parent/worker startup gates check the same predecessor chain, sealed receipt/inventory identities
and unchanged artifact bytes. They do not re-run prior workload semantics. Final campaign
verification independently reconstructs every receipt again; there is no public skip switch.

The verifier reads all registered ordinal directories, checks exact order, unique attempts/run
IDs, consumed live authorization digests, predecessor chains, receipt identities, complete eligible
prior outcomes, UTC ordering and nondecreasing monotonic clocks/durations. It does not use file
modification times. Comparing a favorable subset, copied run directory, unrelated campaign,
repeated ordinal or unresolved earlier attempt is rejected. End clocks and durations describe
recorded local execution; they are not authenticated hardware timestamps.

### Receipt and population consistency

New substantive public artifacts: attempt.json, authorization.json, parent_custody.json,
attempt_environment.json and worker/initial_resources.json. They join the prior fixed public
population; all are inventoried and sealed. Campaign registration/terminal evidence is verified
separately and linked into receipts and final comparison, avoiding cyclic self-hashes.

Launcher/worker PIDs must be genuine positive integers, distinct; sample counter PIDs must be
genuine positive integers matching the worker. retry_performed must be exactly false. Startup,
native/job termination, launcher exit, worker completion/error, monitoring, legacy outcome/exit,
progression eligibility and parent status/reason must agree. Recomputed report comparison must
agree with both worker and monitor semantic statuses. REVIEW_REQUIRED cannot become COMPLETE.
A semantically mismatched completed workload is distinct from malformed structural evidence
and from an eligible receipt. Sticky resource/custody failures are retained.

seal and verify reconstruct through the same derive function. After substantive artifact/source
checks, the final resource reconciliation can invalidate earlier successful observations. It
clears metrics/semantic/population consistently; verify reconstructs the same failed result.
Only the seal's own final write is outside the resource-finalization envelope.

Initial depth receipts retain existing GSIS/ESPN seed counts/digests and four exact logical
query identities, per-query rows, direct/reverse totals, LOAD's unique retained physical record
count, fetch/exhaustion/cleanup evidence and acquisition time. No RAW rows, full key inventories,
new per-row hash or crosswalk digest are added. Cross-arm comparison requires exact equality of
all scalar population/seed receipts, in addition to existing semantic fingerprints/reports.
Counts are observations, never fixed historical row-count invariants.

The original fixture observes an ordinary psycopg Cursor and buffered all(); a ServerCursor
in that arm fails. Candidate fixtures retain the existing named/non-withhold ServerCursor,
exact streaming options, 2000-row bound and cleanup checks. Fetch wall is an outer envelope
containing SQL consume time; it need not equal the inner duration. Acquisition must fit LOAD.
SQL counts and stage totals reconcile independently.

PBP reconciliation uses the existing validated Discovery coverage raw.nflverse_pbp.raw_payload,
the existing registered FIELDS and accepted BATCH_SIZE/MAX_RAW_VERSIONS/MAX_MATCH_REFERENCES.
It compares all coverage counts, eligible/noneligible and matching references, field-state
population, completion/diagnostics, SQL and stage populations. The terminal batch is empty,
every prior batch is nonempty and within the existing bound; totals/caps and execute/consume/
remainder timing envelopes reconcile. Batch summary is recomputed using the unchanged legacy
batch_summary. PBP queries, fields, caps and algorithms are not modified.

### Live authorization and trusted bootstrap

A resolved manifest is content-bound, not automatically reviewed. A live campaign requires a
closed review record containing a safe review reference, manifest/campaign identity, resolved
approved diagnostic commit/tree/content identity and an implementation-bound integration evidence
reference. Every single-arm authorization additionally binds campaign/attempt/arm/ordinal and
all existing explicit permissions. Its exact content digest and sanitized closed content are
preserved in authorization.json; these fields permit recomputation without credentials.

The future integration reference has its own version, exact evidence-file SHA256, safe review
reference and approved diagnostic identity. The referenced closed evidence must identify
accepted disposable PostgreSQL integration, the exact frozen original/candidate source binding,
reviewed diagnostics and sanitized database/server/protection verification. A Boolean alone,
unresolved commit or synthetic evidence never satisfies it. No accepted integration evidence,
live review or live authorization is created by this checkpoint.

Before reservation the parent verifies its actual nfl_quant module origins and bound diagnostic
bytes. The worker preserves barrier-first source/campaign/attempt/authorization/origin checks
before workload imports or operational engine construction. Private job checksum/token/PID and
actual Windows containment remain required. Parent initial/final origin receipts are checked.

The Python interpreter, loader, fixed CLI/bootstrap and approved local code are the trust base:
code necessarily executes to verify its own origins. Public digests are unkeyed integrity and
consistency evidence; they do not authenticate an operator or defeat a privileged coherent
rewrite of all code/files/hashes. There is no accept-any-commit/provenance-bypass switch.

All output operations use exclusive file/directory creation. Known frozen archives, bound
source/settings/configuration roots (except dedicated ignored tmp), .git/.aws/.codex/.agents
and .env paths are prohibited. freeze, campaign creation and comparison results do not overwrite
existing evidence. Failed reservations remain visible even when later artifact finalization fails.

### Environment and integration boundary

Static manifest identity now includes resolved interpreter path/SHA256, Python/platform/OS and
architecture/bitness, existing dependency versions, CPU model/logical count, installed physical
memory and explicit availability limitations. Hardware probes use local Windows APIs/registry;
no database settings or credentials are read. Each attempt records UTC/monotonic start/end,
initial available physical memory, initial available virtual address space for the observing
parent process, actual pre-spawn guard sample and canonical settings-root binding. Unavailable
values remain null with a limitation, never invented zero measurements.

22528 MiB initial available-memory scheduling guidance remains separate from the unchanged
8192 MiB available-memory guard. It is not an extra performance threshold or OS memory limit.
No identical OS/database cache state is claimed. Offline database identity is explicitly
UNAVAILABLE_OFFLINE. MEM-02C must separately establish a credential-free digest of the approved
database endpoint/database identity, server version and exact effective REPEATABLE READ/READ ONLY,
statement_timeout/lock_timeout and protection markers under the reviewed allowlisted session.
No operational connection identity is resolved and no PostgreSQL query is executed here.

### MEM-02B.1 QA and exact reviewed delta

Final actual commands/counts/durations, intermediate failures, archive/evidence preservation and
the exact reviewed-population delta are recorded below after the verification gate completes.

## REC-01 through REC-08A — final offline acceptance and publication boundary

This section supersedes the earlier in-progress status, the v1/v1_1 comparative schema references,
and the unfinished MEM-02B.1 QA subsection. All earlier measurements remain historical.
REC-07 passed at 2026-12-05T05:42:00.834674+00:00 (December 4, 23:42 Mexico City).
The accepted execution was performed before any publication commits, at BASE
`5237d85045a4138764ed06fc67b3eaa6aa67ca26` with exact reviewed working-tree contents.

### Recovery and final contract

The interrupted Codex run left a 209-pass log but subsequently changed one test file.
REC-03 preserved the full 34-file implementation and 52-file review export; REC-04 identified
that installed physical memory was still inferred from OS-usable memory. REC-05 corrected
only environment.py, receipts.py, contracts.py, test_authority_environment.py and test_integrity.py.
GlobalMemoryStatusEx supplies OS-usable physical and available physical/virtual observations;
GetPhysicallyInstalledSystemMemory supplies installed RAM in KiB, converted to bytes. Missing
observations remain null with explicit limitations. Both hardware fields are reconciled.
REC-06B.1 removed three exception-clause parentheses for Python 3.14 Ruff formatting; AST unchanged.

Current manifest: `remediation_memory_comparison_manifest_v1_2`.
Current receipt/comparison: `remediation_memory_comparison_v1_2`.
Prior v1 and v1_1 comparative receipts are rejected without rewriting. Campaign, attempt,
protocol, authorization, review, integration-reference and legacy profiling versions remain
unchanged. The exact performance evaluate() AST remains identical to reviewed MEM-02B.

| Finding | Final offline disposition |
| --- | --- |
| MEM-BF001 | Campaign order, exclusivity and predecessor integrity accepted offline |
| MEM-BF002 | Receipt consistency and re-sealed contradictory evidence checks accepted offline |
| MEM-BF003 | Depth/PBP populations and cursor/retrieval contract accepted offline |
| MEM-BF004 | Authorization/custody contract accepted offline; real authorization not issued |
| MEM-BF005 | Hardware distinction and environment reconciliation accepted offline |
| MEM-REC-F001 | Post-QA test modification resolved by correction and full revalidation |

### Actual final QA

| Suite | Result | Evidence scope |
| --- | --- | --- |
| Comparative | 215 passed in 248.53s | Final v1_2, REC-06C |
| Synchronization | 181 passed in 2.62s | Recovered MEM-02B.1 run, includes 77 focused |
| Remediation | 711 passed in 34.11s | Recovered |
| NFLverse ingestion | 189 passed in 2.06s | Recovered |
| Original-bound legacy profiler | 126 passed in 18.48s | Recovered |
| Ruff lint | PASS | Final comparative scope |
| Ruff format | 25 files already formatted | Final comparative scope |

The combined distinct-suite count is 1,422, not a single pytest invocation. Earlier collection,
row-accounting and source-binding failures and earlier 179/209-pass logs are preserved.
Focused recovery QA: six tests passed, then six again after formatting. The final full comparative
suite includes those cases. Git LF/CRLF notices are not failures. The final command used the
reviewed `tmp/run_mem02a_offline_pytest.py` launcher from the candidate worktree:

```powershell
& $Python tmp/run_mem02a_offline_pytest.py -q tests/diagnostics/remediation_memory_comparison -x --tb=short --basetemp tmp/mem02b1-rec06c-659b98ac52a040ab8e5a2b572480e033/pytest-temp
```

REC-07 reverified the six existing complete receipts in O,C / C,O / O,C order through the
actual offline comparator; result `SYNTHETIC_ONLY`, no workers launched and no production
performance verified. Preservation checked 34 implementation files, 206 historical files,
62 prior comparative files, five worktrees, eight frozen MEM-02A files, 24 legacy files bound
by normalized Git bytes and 15 control overlay files. Historical receipts were not overwritten.
Local evidence roots (relative to the memory worktree):

- `tmp/mem02b1-rec03-review-5ba9b9e5fe1a438db98293f6609f44a6.zip` (SHA256 `37fcf73f8c60bee0121dfd28e175e51678c459d9a123fd1e9cd52e09d6d94245`).
- `tmp/mem02b1-rec06c-659b98ac52a040ab8e5a2b572480e033/result.json` (SHA256 `60b95fb3d207b7e5bc16ba7a647fe40693cdd7d94eaf2dd4bfb595602634ae9c`).
- Same QA root `inputs.json` (SHA256 `a89d20a58fc50e67fa85ef022a2d5bf9fab12b46e385fa86f19b6a97c466e679`).
- `tmp/mem02b1-rec07-e21f81db9d954e19a09318f3122f7eca/` (result, exact tested inventory, synthetic comparison).

REC-08A changes these two documentation files only. A separate publication inventory records
new documentation hashes, while the earlier QA-bound inventory and document preimages are
preserved. Runtime/test bytes remain identical. Do not reinterpret prior synthetic receipt HEADs
or rerun the exact historical REC-07 against the new documentation/committed HEAD as if unchanged.

### Publication and next gate

Proposed two local commits (pending separate authorization): C contains the exact source.py
optimization and six supporting tests/fixtures; D adds the final comparative diagnostics, tests,
CLI and documentation. This avoids recreating untested intermediate MEM-02B/v1/v1_1 commits.
The original production identity remains BASE; do not use C alone as a standalone accepted
runtime with the legacy profiler. Verify Git blobs and raw checkout bytes independently.
Prepare a new original execution commit from BASE plus only D's reviewed diagnostic overlay,
and a separate candidate execution checkout at D. Use new isolated LF checkouts and exact
resolved commits/trees; never mutate an old worktree or its index to switch arms. Follow the
post-review freeze procedure above, using the current campaign-based comparator interface.
No live campaign or authorization is created by publication. MEM-02C.1 readiness must first
establish a separately approved disposable target. MEM-02C must verify actual driver buffering,
remote portal cleanup, read-only/isolation/timeout enforcement and transactional equivalence.
MEM-04A real comparison is later and separately authorized. CRD-F012 and CRD-F013 remain OPEN.
Operational apply remains NOT AUTHORIZED.

## PR #51 review follow-up — explicit QA scopes and Python grammar

REC-08D.1 reproduced the original profiler failure from candidate execution head
`73f3bc07cbb82135163d58ad2e4a5083bc617a9a`: the legacy SyntheticEngine cannot
satisfy the new depth streaming dialect contract; discovery raises SOURCE_INTEGRITY_FAILURE.
This is a cross-version test/runtime mismatch, not evidence that a real psycopg cursor fails.
The 126 original-bound results and 215 comparative results remain historical evidence for
their exact previously reviewed bytes. No historical receipt is rewritten.

The PR review correction retains the declared Python >=3.12 grammar in environment.py by
catching the same AttributeError/OSError tuple through a named constant. It does not alter
observations, schema versions, performance thresholds or source.py. Grammar checks at 3.12
and 3.13 do not assert full runtime compatibility of the repository on those interpreters.

The root pytest configuration separates three scopes. It does not change pyproject.toml,
pytest testpaths, the frozen legacy profiler, or any production source:

| Scope | Invocation and meaning |
| --- | --- |
| Standard | `python -m pytest` or ordinary test paths in the candidate; both specialized directories are excluded before collection and reported as separate scopes. |
| Original-bound | Run `tests/diagnostics/remediation_profiling` in an isolated original checkout at BASE, using the protected offline launcher and `--confcutdir` set to the original root; selecting it directly in the candidate raises a usage error. |
| Evidence-bound comparative | Explicitly select `tests/diagnostics/remediation_memory_comparison` or nodes within it. Do not combine with standard paths. Missing required fixture evidence is a test failure/error, never an acceptance skip. |

A standard PASS is not an acceptance result for either specialized scope. Keep and report
separate suite results. All checkpoint validation uses the reviewed offline launcher, not
an unclassified full pytest execution. The comparative suite retains its original test cases,
fixture constraints and actual six-worker synthetic campaign. The new portable routing tests
use only temporary miniature pytest trees, with no NFLQuant workload in their subprocesses.

For new comparative QA, create a fresh disposable candidate checkout under the same workspace
`tmp` directory (so the archive path resolution remains valid), with a NEW nested
`tmp/mem02b-original-control` checkout at BASE. Use LF checkout settings; bind the exact revised
diagnostic bytes in both arms. Do not reuse the REC-06C control overlay or its output directory.
The existing pinned acceptance archives remain read-only prerequisites. Run the complete
comparative suite with the protected launcher against a new exclusive pytest basetemp;
validate the six registered receipts as SYNTHETIC_ONLY. This is not real PostgreSQL QA.
The original-bound legacy suite remains runnable in the independent original checkout.

The new QA scope tests, targeted hardware tests, scoped lint/format, standard collection and
fresh comparative regression must be validated before claiming the PR compatibility correction
accepted. The final diagnostic commit must be resolved again after review. Production C,
the exact source patch, the historical profiler and performance arithmetic remain frozen.
MEM-02C and MEM-04A still require separately reviewed authorization and evidence.
