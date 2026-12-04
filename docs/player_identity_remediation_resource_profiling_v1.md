# Resource Profiling & Bottleneck Attribution V1 â€” PP-03 CP3.3b.8B.1

Status: preserved PROF-02B baseline and PROF-03 detailed profile **ACCEPTED** after offline
custody, lifecycle/resource and semantic verification on 2026-12-04. Primary CRD-F012 memory
and CRD-F013 runtime bottlenecks are attributed; both findings remain **OPEN** for optimization.
See [accepted measurements, archive inventory and findings](player_identity_remediation_resource_profiling_v1_results.md).
This acceptance/publication gate is documentation only; no new live profiling, PostgreSQL
query, optimization or operational apply was performed. No new packages are required.

## Provenance and custody

PR #49 was verified merged. Accepted approval head:
`4230e8b8951eacb5a83828c17a6637d44c2231a0`. Fetched main/merge baseline:
`cf8e41d3872ba7303f0676462ee44b21809c644c`; the accepted and merge trees match.
Schema reference: `8ea40b1635c2` (reference only; no PostgreSQL inspection/migration).

Worktree: `D:\PycharmProjects\NFLQuant\tmp\pp03-resource-profiling-v1`.
Branch: `feat/player-identity-remediation-resource-profiling-v1`.
The original dirty checkout, staged extensionless draft, other worktrees and stash are preserved.

Every invocation checks accepted source files against the merge baseline, allowing checkout
CRLF conversion only, and records working file SHA256s, HEAD, and diagnostic source SHA256s.
No fetch, checkout, or git mutation is performed by the harness. Provenance is verified again
inside each live worker before engine construction. No diagnostic module is imported by
accepted remediation code.

Archive root: `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp3363`.
All nine targets in `archive_inventory.json` must have matching sizes/checksums and resolve
inside that root. The inventory itself is hashed. Original `Source` locations are never read.
The manifest is `nflquant_cp3363_evidence_zwso21b4/qa_evidence_manifest.json`; reports are
`nflquant_cp3363_batch04_05_gay1fnbm/discovery_run_1.json` and `discovery_run_2.json`.
They are validated using accepted Discovery V1 validation and compared ignoring only
`created_at`. Exact source ID, selections and candidate filter come from those reports,
never names. The historical selections are 2024:53, 2025:54, 2026:57; these are provenance,
not a substitute for deriving scope from the checked archive.

## Modes and architecture

Entrypoint: `scripts/diagnostics/profile_player_identity_remediation.py`.
Default mode: `preflight`. There is no automatic progression between live batches or retry.

| Mode | Workload | Database |
| --- | --- | --- |
| preflight | Local git/source provenance, dependencies, nine archive hashes, archive validation, native counters, configuration, query inventory | Forbidden |
| self-test | Fresh synthetic workers through **accepted** `discover`, `load_inputs`, `build_plan`, dependency and PBP functions | Forbidden |
| baseline | One fresh accepted discovery, common SQL/resource/protection envelopes and population/PBP counters | Explicit read-only only |
| profile | Same workload plus reversible stage/hash/adapter wrappers | Explicit read-only only |
| targeted | Explicit `pbp-batches` selection after completed profile review; repeat accepted bounded discovery to inspect PBP batch variability | Explicit read-only only |

The parent serially creates a fresh contained worker with the current interpreter and
isolated-worktree `PYTHONPATH`. On Windows the venv launcher and actual Python worker may
have different PIDs; both are recorded. Only the actual worker is sampled. Child stdout
and stderr are discarded in favor of fixed safe structured diagnostics.

Each future live invocation requires all four resource limits (`--wall-seconds`,
`--process-mib`, `--available-mib`, `--sample-ms`) **and** an explicit bounded
`--startup-seconds`. Values must be finite and positive; sampling is 10â€“10000 ms and
nominal samples are capped at 100000. These are operator-selected diagnostic safeguards,
not accepted production budgets. Offline defaults remain 60s / 2048 MiB / 64 MiB / 25ms,
with a 10s synthetic startup deadline.

No-database modes retain engine-construction, connection, network and PlayerStore
tripwires across parent execution and finalization; synthetic workers retain their own
tripwires. Custody capture is itself a no-database operation.

## PROF-01.1 â€” PH-F001 monitored startup and local single flight

Before any worker can resolve operational settings, construct an engine or start discovery:

1. The parent validates limits and, for live modes, exclusively acquires the local lease.
2. It checks the current system-memory floor before creating any worker.
3. It creates a Windows Job Object with KILL_ON_JOB_CLOSE, no breakaway permission and a
   non-inherited job handle. The launcher is created **suspended**, assigned and checked
   for job membership, then resumed. Assignment/resume failure has no uncontained fallback.
4. The worker publishes PID, run token and private job-file SHA256, then waits at a bounded
   barrier. It has not imported the accepted workload or resolved operational settings.
5. The parent verifies the handshake/job binding, opens the actual worker's native monitoring
   handle, verifies job membership and samples working set/private bytes/native lifetime peak/
   system memory/CPU. It rechecks the startup deadline after potentially slow counter reads.
6. Only after those checks pass does the parent atomically publish the matching start release.
7. The worker checks cancellation, verifies accepted and diagnostic bytes **before accepted
   workload imports**, captures worker-initial custody and compares it with the parent
   binding. It checks cancellation immediately before engine construction and discovery.

Missing/delayed handshakes, handle failure, cancellation and startup timeout never release
the barrier. Launcher exit is not evidence of descendant termination. Failure cleanup first
requests cooperative cancellation (0.5s), then terminates the entire Job Object if necessary
and checks that it has no active processes (up to 5s). A known actual worker additionally
requires a signaled native process handle, with a bounded wait for the small gap between
job accounting and process-handle signaling. Unknown PID cleanup can be proved by an empty
contained tree, but cannot establish worker identity or successful measurement startup.
The status records the termination basis, identity, barrier, process-tree and native-worker
results independently. Any unverified result remains incomplete.

Normal shutdown also allows a bounded native-signal/job-accounting drain after launcher
exit: cancellation prevents further work, and both proofs must arrive. A descendant still
alive after that drain is stopped and the run remains incomplete. This handles Windows
accounting lag without treating launcher exit itself as proof. Native signaling and job
termination checks are bounded individually; this is not a hard real-time shutdown deadline.

Closing the last non-inherited job handle kills its assigned descendants, including on
parent exit. This is **lifecycle containment**, not an OS memory/CPU limit. No completion
seal exists after an abrupt parent interruption. A pre-assignment suspended launcher has
not executed workload instructions; interrupted or uncertain ownership still requires
manual recovery rather than a cleanup-success claim.

Live single flight uses CREATE_NEW and an exclusive Windows file handle at:
`<canonical settings root>\tmp\profiling-locks\<settings-root SHA256>.lock`.
It serializes independent live invocations using that canonical settings directory, including
its path aliases, without resolving database settings or using PostgreSQL advisory locks.
Preflight and self-test do not acquire a live lease. Normal verified cleanup deletes only
the still-owned file object; uncertain cleanup or abrupt interruption leaves the marker.
Existing/unknown markers are never automatically deleted, stolen or overwritten.

Recovery is manual: preserve the marker and run outputs; inspect the recorded owner PID,
run token/job name and private `_launcher.json`/`_worker_pid.json`. A sharing denial is
not permission to delete a marker. Account for PID reuse and verify that the owner and
contained descendants have stopped. If this cannot be established, retain the marker and
do not start another live invocation. Only after independent verification may an operator
preserve/rename the stale marker and explicitly retry. There is no force-unlock option.
This is local settings-directory exclusion, not operator authentication, distributed
exclusion, DB-target equivalence across different configuration directories, or protection
against external writers.

## PROF-01.1 â€” PH-F002 final resource reconciliation

The guard checks current working set, current private bytes, native **lifetime working-set
high-water mark**, available physical memory and elapsed wall time. A confirmed native
peak at/above the process budget invalidates a measurement even after current working set
falls. Every confirmed violation is retained, including simultaneous wall and memory
violations; later lower observations cannot clear one.

After verified termination it reconciles the last parent sample, parent extrema across all
samples, the final worker-native checkpoint, post-exit native counters where available,
all earlier violations and total observed elapsed time. Invalid/missing required observations
produce UNVERIFIED, never zero substitution. Post-exit unavailability is explicit `null`.
A verified last parent sample and final worker checkpoint can establish the resource gate
when post-exit counters are unavailable; the optional native counters are still reported.

The root wall clock includes parent preflight, worker startup/work, custody verification,
substantive artifact persistence and integrity checking through the final reconciliation
checkpoint. Each worker's own invocation elapsed time is separate from that overall budget,
so synthetic overhead deltas do not accidentally include earlier workers. The final completion
seal's own write is excluded from its recorded checkpoint; persistence failure produces no
valid seal. This remains a **sampled diagnostic guard**, not hard real-time or hard OS
resource enforcement. There is no exact transient private-byte peak, job-wide memory budget,
allocation measurement from peak subtraction, or accepted production SLO.

## PROF-01.1 â€” PH-F003 custody, completion and targeted prerequisites

Historical archive identity is anchored to the inventory SHA256 recorded by accepted PROF-01:
`545dc63bc46a242473d10c84f30a15ff7153d5ea6827211e31e4a41e283ce83a`.
A newly authored inventory is not independent proof of historical provenance. Its exact
nine-file population, sizes and checksums must match. The archive is never regenerated.

Custody binds the accepted source bytes/import origins, diagnostic file population/bytes,
HEAD, inventory identity, all nine archive objects, exact archived selections/filter and
validated reference reports. Boundaries are parent initial preflight, worker initial,
worker post-workload final and parent final verification. The parent checks again immediately
before the final seal, after substantive artifact persistence, and verifies artifact integrity.
A changed archive, source or diagnostic implementation produces CUSTODY_FAILURE. These are
boundary integrity checks, not continuous filesystem immutability or cryptographic
authentication against a privileged local actor.

The new diagnostic run receipt is `profiling_run_v1_1`; accepted business fingerprints and
discovery contracts are unchanged. `measurement_summary.json` preserves measured evidence.
`artifact_inventory.json` hashes all public substantive artifacts, excluding itself, the
final root `profiling_summary.json` seal and private IPC. The seal binds the inventory,
input custody, reconciled resources and gate fields with a separate unkeyed diagnostic
digest, avoiding a self-hash cycle. The seal is required; a partial discovery report alone
never establishes completion. These checks provide integrity/consistency, not signatures.

| Field | Meaning |
| --- | --- |
| measurement_completed | Workload/measurement artifacts completed, independently of acceptance gates |
| measurement_artifacts_status | Required worker artifact population present, or incomplete |
| worker_termination_verified | Empty containment plus native worker signaling when identified |
| monitoring_status | Startup/monitoring contract verified, or unverified |
| resource_reconciliation_status | VERIFIED, VIOLATED or UNVERIFIED (NOT_APPLICABLE for no-worker preflight) |
| input_custody_status | VERIFIED, FAILED or UNVERIFIED across the custody boundaries |
| semantic_comparison_status | MATCH, REVIEW_REQUIRED or NOT_AVAILABLE; preflight is NOT_APPLICABLE |
| complete | Measurement integrity gates passed; may still require semantic review |
| progression_eligible | Integrity passed and semantics match; always false for no-database modes |
| automatic_progression | Always false; no execution authorization is inferred |

Preflight has `measurement_completed=false` and no worker termination claim; its successful
verification is `PREFLIGHT_PASS`. For completed workers, the console/exit contract is:

| Outcome | Exit | Meaning |
| --- | --- | --- |
| COMPLETE_MATCH | 0 | Completed, all integrity gates verified, semantic match |
| COMPLETE_REVIEW_REQUIRED | 2 | Completed valid diagnostic evidence with differing semantics; stop for review |
| INCOMPLETE | 1 | Missing/failed measurement, monitoring, termination or resource guarantee |
| CUSTODY_FAILURE | 3 | Archive/implementation/artifact custody failed; preserve evidence and stop |

PREFLIGHT_PASS also exits 0. Configuration/output failures exit 1. Semantic differences
retain their exact differing surfaces and original artifacts. They are neither forced to
historical equality nor automatically attributed to database drift/instrumentation defects.

Targeted mode remains explicitly selected and conditional. It requires a valid prior
`profile` completion seal, exact required artifact population/checksums, current diagnostic/
accepted provenance, matching custody at every boundary, worker-result/measurement consistency,
verified startup/termination, independently recomputed resource reconciliation and accepted
semantic validation/comparison. The prior profile must have MATCH and progression eligibility;
review confirmation does not override REVIEW_REQUIRED or failed gates. A local
`--review-confirmed` flag is an operator assertion, not authentication. Public live targeted
mode rejects synthetic-profile receipts. Offline tests exercise valid synthetic proof sets
through an explicitly synthetic validator context only. A JSON containing mode/complete flags
does not trigger discovery or satisfy these prerequisites.

## Exact accepted call path and observable boundaries

`discovery.discover` validates scope, then:

1. `evidence.load_evidence` â†’ checked local bytes â†’ parse/structured records â†’
   `identity_projection`/record fingerprints â†’ identity indexes; `record_identifiers` and
   `relevant_identity_records` expand the external closure.
2. `engine.connect` â†’ REPEATABLE READ transaction â†’ READ ONLY â†’ unchanged 15s statement
   and 2s lock timeouts â†’ `SHOW` verification of read-only and isolation.
3. `synchronization.source.load_inputs` â†’ RUN_SQL/ROWS_SQL â†’
   `verify_player_stats_raw` â†’ `adapt_player_stats`/`semantic_hash` (including accepted
   signed-zero compatibility) â†’ all MAPPINGS_SQL/PLAYERS_SQL â†’ weekly/snapshot direct
   DEPTH_SQL â†’ weekly/snapshot reverse DEPTH_SQL â†’ dedup/`adapt_depth_chart` validation
   â†’ compact crosswalk projection â†’ GAMES_SQL/TEAMS_SQL.
4. `synchronization.plan.build_plan` â†’ source grouping/game-team diagnostics â†’ ordered
   crosswalk and forward/reverse/owner indexes â†’ full candidates â†’ candidate filtering â†’
   relevant identity inventory â†’ snapshot construction/hash â†’ final normalization and
   synchronization fingerprint. `hashing.canonical_json` performs existing normalization,
   serialization, UTF-8 encoding and SHA256 via `build_source_record_hash`.
5. `crosswalk.investigate` â†’ `repository.aliases`, `depth_records`, `bounded`, PLAYERS
   â†’ external closure fixed point. `dependencies.discover_dependencies` â†’ FK catalog,
   quoted scoped FK counts, RLS visibility â†’ `reachability.prove_empty_statistics_path`.
6. `dependencies.raw_references` â†’ six basic RAW aggregates â†’
   `pbp_references.inspect_pbp` â†’ existing 2000-row keyset queries/savepoints â†’ field
   states/eligibility/occurrence/version/play accounting and accepted diagnostics.
7. Connection closes. Candidate-local `crosswalk.connected` â†’ `classification.classify`
   (including existing evidence assertions) â†’ compact report normalization â†’ existing
   discovery digest. Diagnostic validation/comparison/output follow outside that snapshot.

Source inspection establishes this call graph and its materialization boundaries. The
separate accepted live results now attribute the primary observed memory peak to S09 depth
materialization and runtime to PBP execute envelopes, with their measurement limitations.
Source inspection alone did not establish those findings.

| Stage | Measured boundary / limitation |
| --- | --- |
| S01 initialization/imports | Worker imports; interpreter startup remains in parent spawn envelope |
| S02 external evidence | Existing complete loader; includes initial external indexing |
| S03 external indexing/closure | Closure calls measured; initial indexing **COMBINED S02** |
| S04 connection/snapshot | Connect and protection statements; not whole connection lifetime |
| S05 pinned observations | Run/observation query execute and result consumption |
| S06 RAW verification | Aggregate per-record verifier calls, no per-row events |
| S07 canonical inventories | All mapping/player execute/consumption; list copies in LOAD |
| S08 direct depth | Both era queries in initial direct pair |
| S09 reverse depth | Both era queries in initial reverse pair, even empty ESPN set |
| S10 depth validation/projection | Adapter cost measured; compact projection **COMBINED LOAD** |
| S11 game/team context | Execute/consumption; list construction **COMBINED LOAD** |
| S12 source grouping | **COMBINED S13**, no separate reliable function boundary |
| S13 full sync plan | Entire accepted construction including ordering/filtering/inventory |
| S14 source snapshot | Existing hash measured; construction **COMBINED S13** |
| S15 sync normalization/hash | Existing top-level normalization alias and fingerprint |
| S16 connected scope | Investigation and local connected closures, canonical/depth queries |
| S17 dependencies | FK/visibility/count queries and accepted reachability analysis |
| S18 six RAW surfaces | Six existing SQL execute/consumption envelopes |
| S19 historical PBP | Complete accepted inspector, batch envelopes and existing counts |
| S20 classify/compact report | classify calls measured; report assembly **COMBINED DISCOVERY** |
| S21 discovery digest/output | Existing final digest plus separate OUTPUT envelope; assembly combined |

`stage_metrics.json` contains the stable catalog, limitations and actual call metrics.
A stage with no calls is **NOT_MEASURED**, never inferred to cost zero. Additional parent
envelopes are DISCOVERY, LOAD, RAW_ALL, REPORT_NORMALIZE, VALIDATION, OUTPUT; nested hash
envelopes distinguish aggregate snapshot/sync/discovery hashing from record/other JSON.
The full synchronization plan is neither retained by the recorder nor written to disk.

## Metric definitions, queries and populations

Wall time uses `perf_counter`; process CPU uses `process_time` and native process times.
Inclusive times overlap. Exclusive wall/CPU subtract only measured nested children; summing
inclusive stages is invalid. Uninstrumented Python loops and profiler overhead remain in
parent exclusive remainders. Coarse stage entry/exit use native Windows counters. Hot
record verification/serialization calls aggregate counts/timing only, without native
sampling, per-record files, field events, retained payloads, or duplicate serialized buffers.

`GetProcessMemoryInfo` reports current working set, private bytes and **native lifetime peak
working set**. `GlobalMemoryStatusEx` reports available physical memory. Parent stage maxima
are sampled working sets associated with the latest private heartbeat, not allocation
measurements or exact allocation peaks. Short stages may have no parent sample. Worker final
checkpoint and post-exit native counters are distinguished; post-exit unavailable counters
are null. A cumulative peak is never subtracted to estimate stage allocation. No shallow
object-size totals or whole-discovery tracemalloc are collected.

The query inventory uses Q_RUN, Q_OBSERVATIONS, Q_ALL_MAPPINGS, Q_ALL_PLAYERS, Q_GAMES,
Q_TEAMS, per-era Q_DEPTH_*_direct/reverse/closure, Q_ALIASES, Q_OWNERS, Q_FK_CATALOG,
Q_FK_COUNTS, Q_RLS, Q_RAW_1â€¦6 and Q_PBP_KEYSET. It records component, relations, pagination,
execute counts and consumed populations. SQL parameters/RAW payloads/arbitrary ingestion
parameters/URLs/credentials are not logged. Known SQL is matched exactly after whitespace
and expanding-placeholder normalization; only accepted quoted FK count shapes are dynamic.

Execute envelopes and consumed result methods/iteration are timed separately. Buffering,
network, PostgreSQL execution, driver decoding and materialization can overlap inside
execute; these are **not pure server CPU**. Iteration times only `next()`, excluding caller
processing. Returned populations do not imply database-wide counts. Physical observation
rows come from Q_OBSERVATIONS consumed rows; selected appearances, unique loaded runs,
canonical mappings/players, distinct selected GSIS IDs, compact/unique physical crosswalk,
games and teams come from existing input collections. Per-era direct/reverse populations
are query consumed rows, so duplicates across calls are not summed as unique records.

Existing hashing is only wrapped. Hash canonical-JSON return character counts are observed
without another serialization/encoding. Characters are **not UTF-8 byte sizes**. Normalization
and JSON serialization inside existing hash calls remain combined; UTF-8 encoding time
is **NOT_MEASURED separately**, included in the hash envelope. Sorting JSON aliases not
passing through that existing hash function are outside those counters.

PBP batch metrics include nonempty batches, consumed terminal-empty behavior, rows, wall,
execute/consumption, Python-plus-transaction remainder, p50/p95/p99 (linear interpolation),
and first/last batch latency. The remainder includes savepoint/control/profiler overhead,
not pure loop CPU. Existing returned populations supply eligible/noneligible versions,
field-state evaluation totals, matching references/versions/plays, diagnostics and completion.
The 48-field registry, batch 2000, cap 500000, reference cap 20000, keyset progression and
all accepted coverage diagnostics are unchanged. No all-field event logs are produced.

Synthetic self-test runs unwrapped, minimally instrumented and detailed accepted discovery
in separate fresh workers, with one source observation and PBP batches 2000/1/0, including
eligible/noneligible rows and one matching reference. It compares exact semantic reports
and records total wall deltas/ratios. One synthetic triplet includes startup/monitor noise;
it is **not a live overhead estimate**, and a negative delta is not proof of acceleration.
Focused tests cover nested accounting, exceptions, guards, incomplete workers, custody,
exclusive output, secret-safe errors, tripwires and changed fingerprints.

## Live safety and semantic comparison

Only explicit live modes construct an engine using existing `get_settings()`/`build_engine`.
Settings resolve from the root working directory, without printing `.env`. SQL echo must
be off. The supported psycopg PostgreSQL driver receives `postgresql_readonly=True` and
REPEATABLE READ before connection. The accepted transaction then executes/verifies its
unchanged protections before any business query. Unknown SQL and failed diagnostic safety
checks raise a BaseException tripwire so accepted recoverable-query handlers cannot turn
an instrumentation failure into silently incomplete successful coverage. A driver event
also rejects mutation/maintenance/locking statements. There is no PlayerStore, writer lock,
maintenance, EXPLAIN, arbitrary SQL, DML/DDL or operational audit path in the harness.

Every completed live report is validated by accepted `validate_discovery`; available evidence,
identity, dependency and discovery hashes are recomputed by that validator. Snapshot bytes
are intentionally absent from the compact report: its fingerprint is compared, not falsely
claimed recomputed from missing data. Full report bodies are compared against the accepted
archive ignoring only `created_at`, with exact differing top-level and coverage surfaces.
Selections/population/dispositions/counts/RAW diagnostics/safety are included in that equality.
A difference is labeled `DATABASE_DRIFT_OR_INSTRUMENTATION_UNESTABLISHED`. It is never
repaired or forced to match. Review before proceeding. The preserved baseline/profile reports
now match each other and both historical reports,
ignoring only `created_at`, as recorded in the results document. Performance differences
between two runs remain observational, not an isolated instrumentation overhead estimate.
A match never authorizes operational apply.

## Artifacts and completion

Every invocation requires a **new** output directory. Existing directories/files are rejected,
and output under the acceptance archive or tracked repository content is forbidden.
Default output is ignored `tmp/profiling-<uuid>`. Nothing overwrites an archive.

Root: `preflight.json`, `environment.json`, `measurement_summary.json`, `custody_verification.json`,
`profiling_summary.json` (final seal), `artifact_inventory.json`;
self-test adds `self_test.json` and unwrapped/minimal/instrumented directories.
Each worker has `stage_metrics.json`, `memory_samples.json`, `sql_summary.json`,
`pbp_batch_metrics.json`, `semantic_comparison.json`, `discovery_report.json`,
`query_inventory.json`, `worker_result.json`, `measurement_status.json` where reached.
The inventory records sizes/SHA256s of all completed artifacts except its own
self-referential checksum, final root completion seal, and private `_` IPC files. Synthetic evidence is local fixture
data only. No full synchronization artifact or RAW inventory is produced.

Console output uses the distinct v1.1 outcomes and exits documented above, plus mode/output
location. A completed review-required measurement is preserved but cannot progress.
Any failure, unverified termination, partial artifact, guard violation, semantic difference
or missing protection is a stopping condition. Do not retry automatically or increase
timeouts/caps. The targeted mode requires a verified eligible profile artifact set, explicit review
confirmation and `pbp-batches`; it repeats the accepted full scope under the same original
PBP bounds and operator budgets. It is not a PBP-only alternative resolver or optimization.
Read-only EXPLAIN without execution may be proposed after reviewing measurements; query
plans are not collected here and EXPLAIN ANALYZE is never automatic.

## PowerShell runbook

Use the existing root venv and reviewed isolated worktree. These are separate operator batches;
PROF-02/03 were **not executed in PROF-01.1**; subsequently preserved live runs are now
accepted in the results document. The commands below remain reference instructions, not
execution authorization. PROF-04 is DEFERRED / NOT REQUIRED FOR CURRENT ATTRIBUTION.
A nonzero exit always stops progression, while exit 2 preserves the distinction of completed review-required
evidence. A zero exit is not operational authorization.

```powershell
$Root = 'D:\PycharmProjects\NFLQuant'
$Worktree = Join-Path $Root 'tmp\pp03-resource-profiling-v1'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Cli = Join-Path $Worktree 'scripts\diagnostics\profile_player_identity_remediation.py'
$Archive = Join-Path $Root 'outputs\player_identity\acceptance\cp3363'
$env:PYTHONPATH = Join-Path $Worktree 'src'
Set-Location $Root

function Assert-ProfilingGate {
    param([int]$Code, [string]$Label)
    switch ($Code) {
        0 { return }
        2 { throw "$Label completed; semantic review required. Preserve artifacts and stop." }
        3 { throw "$Label custody failure. Preserve artifacts and stop." }
        default { throw "$Label incomplete. Preserve artifacts; do not retry automatically." }
    }
}
```

### PROF-01.1 â€” no-database preflight and fresh synthetic acceptance

Prerequisites: accepted git objects, pinned nine-file archive, Windows native APIs, existing
venv. Each output path must be new. Expected console outcomes: `PREFLIGHT_PASS preflight`
and `COMPLETE_MATCH self-test`. Verify the final seals, all custody/resource gates and three
matching synthetic workers. Do not overwrite `prof01-reviewed` or `self-test-reviewed`.

```powershell
$Prof01 = Join-Path $Worktree ('tmp\prof011-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli preflight --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Prof01
Assert-ProfilingGate -Code $LASTEXITCODE -Label 'PROF-01.1 preflight'

$SelfTest = Join-Path $Worktree ('tmp\self-test-prof011-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli self-test --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $SelfTest
Assert-ProfilingGate -Code $LASTEXITCODE -Label 'PROF-01.1 synthetic acceptance'
```

### PROF-02 — baseline reference procedure; preserved PROF-02B now accepted

Prerequisites: reviewed PROF-01.1, explicit later live authorization, no unresolved lease,
and operator-selected diagnostic limits. All five values below are required for live modes.
No accepted production budget is supplied by this runbook. Verify the matched semantic
comparison, custody, native termination and reconciled resources before requesting another
batch. Even a completed measurement with differences stops for review.

```powershell
$Wall = [double](Read-Host 'Diagnostic overall wall budget in seconds')
$ProcessMiB = [double](Read-Host 'Diagnostic worker memory budget in MiB')
$AvailableMiB = [double](Read-Host 'Minimum available physical memory in MiB')
$SampleMs = [double](Read-Host 'Diagnostic sampling interval in milliseconds')
$Startup = [double](Read-Host 'Bounded monitored-start timeout in seconds')
$Limits = @('--wall-seconds', $Wall, '--process-mib', $ProcessMiB,
            '--available-mib', $AvailableMiB, '--sample-ms', $SampleMs,
            '--startup-seconds', $Startup)

$Baseline = Join-Path $Worktree ('tmp\prof02-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli baseline --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Baseline @Limits
Assert-ProfilingGate -Code $LASTEXITCODE -Label 'PROF-02'
```

### PROF-03 — profile reference procedure; preserved run now accepted

Prerequisites: reviewed completed baseline, resolved differences/stopping conditions,
explicit authorization and confirmed limits. The accepted scope, SQL timeouts and PBP
caps remain unchanged. No live semantic equivalence is established by PROF-01.1.

```powershell
$Profile = Join-Path $Worktree ('tmp\prof03-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli profile --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Profile @Limits
Assert-ProfilingGate -Code $LASTEXITCODE -Label 'PROF-03'
```

### PROF-04 — DEFERRED / NOT REQUIRED FOR CURRENT ATTRIBUTION

Prerequisites: intact v1.1 profile receipt/artifacts, verified provenance/custody/resources/
termination, semantic MATCH and explicit human review plus separate execution authorization.
The implementation revalidates those proofs before any worker creation. Review confirmation
is not an identity credential. A failed/review-required prior profile cannot be bypassed by
editing caller flags. No arbitrary SQL, EXPLAIN or alternate PBP scan is supported.

```powershell
$Targeted = Join-Path $Worktree ('tmp\prof04-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli targeted --diagnostic pbp-batches --review-confirmed `
  --reviewed-profile (Join-Path $Profile 'profiling_summary.json') `
  --repo-root $Worktree --settings-root $Root --archive-root $Archive `
  --output $Targeted @Limits
Assert-ProfilingGate -Code $LASTEXITCODE -Label 'PROF-04'
```

## Historical hypotheses and current decision boundary

Source code retains complete pinned observations while selecting copied appearances, all
canonical mapping/player inventories, deduplicated physical depth rows and compact crosswalks.
The synchronization planner builds complete candidates/snapshots before compact discovery.
Before the preserved live measurements, repeated normalization/serialization and keyset PBP
SQL/driver/Python processing were possible contributors with **unverified** attribution.
Those pre-measurement hypotheses are retained here as history. The results document now
provides independent measurements, supported attribution and explicit limits.

Historical reference only: discovery 344.874/344.388 seconds; process peak working sets
8239.09/8244.72 MiB; RAW references 230.506 seconds. Historical PBP: 408647 versions,
48 registered fields, 70 occurrences (41 event, 29 derived), 41 versions/plays matched;
cap 500000. Eight selected candidates, 17 appearances, all blocked, zero mutations.
These are not current-state invariants, resource budgets, or proof of a memory leak.

The earlier PROF-01.1 gate did not establish CRD-F012 root cause. Accepted live measurements
now support overlapping direct/reverse full depth materialization and retained representations
as the primary memory bottleneck, without exact object-level attribution or a leak claim.
PBP execute envelopes dominate measured runtime; they are not server CPU measurements.
CRD-F012 and CRD-F013 optimizations remain **NOT IMPLEMENTED** and findings remain OPEN.
Separate proposed workstreams are CP3.3b.8B.1-M (Discovery Memory Optimization) and
CP3.3b.8B.1-P (Historical PBP Coverage Optimization), detailed in the results document.
No index, streaming, representation, hashing or incremental inventory redesign is accepted
here. Future changes require separate review and semantic/fingerprint equivalence evidence.
Operational apply remains **NOT AUTHORIZED**. CP3.3b.8B.2 and 8C have not begun.

## Realized PROF-01 validation â€” 2026-12-04

Only no-database preflight, synthetic discovery and offline regression tests were executed.
Reviewed artifacts are preserved under this worktree's ignored `tmp/prof01-reviewed` and
`tmp/self-test-reviewed` directories. All nine archive checksums passed. Accepted file
contents and imported module origins matched the isolated worktree. No database settings
were resolved and no PostgreSQL connection was opened by either no-database mode.

All three fresh synthetic workers completed with native worker termination verified.
Unwrapped/minimal/detailed reports matched semantically, ignoring only `created_at`.
PBP accounting exercised 2000/1/0 batches, 96048 field-state evaluations, 2000 eligible and
one noneligible version, and one matching reference. The single synthetic triplet measured
0.797837300 / 0.848910700 / 0.847586100 seconds respectively: detailed minus unwrapped
0.049748800 seconds, ratio 1.062354568. Additional stage instrumentation versus minimal was
-0.001324600 seconds. These noisy synthetic observations establish instrumentation
functionality, not live performance or a reliable overhead percentage.

| Gate | Result |
| --- | --- |
| Focused profiling harness | 61 passed |
| Accepted remediation regressions | 711 passed |
| Accepted synchronization regressions | 104 passed |
| NFLverse ingestion regressions | 189 passed |
| Full pytest, final revision | 4059 passed, 1 warning, 66.83 seconds |
| Ruff lint, entire worktree | All checks passed |
| Focused Ruff format check | 18 files already formatted |
| git diff --check | Passed; no whitespace errors |

The full-suite warning is joblib's Windows physical-core detection fallback to logical
cores; the environment was not modified to silence it. Git's existing LF/CRLF conversion
notices are not whitespace-check failures. At the original PROF-01 validation point the
19 files had intent-to-add entries. They were subsequently committed unchanged as
`1060d4add392cb875d91c7082387188b50dcff25` and published in PR #50. PROF-01.1 continues
on that published implementation; the earlier measurements below remain historical.
Original draft bytes, staged empty blob, branch/HEAD, stash and other worktrees were
preserved. Accepted production/migration files were not modified. PROF-02/03/04 were
**NOT EXECUTED**. No operational database mutation or apply occurred.

## Implementation file inventory

The original PROF-01 commit introduced these 19 files in the isolated worktree; the
PROF-01.1 delta adds the lifecycle/completion controls and focused regression fixtures:

- `docs/player_identity_remediation_resource_profiling_v1.md`
- `scripts/diagnostics/profile_player_identity_remediation.py`
- Under `src/nfl_quant/diagnostics/remediation_profiling/`:
  `__init__.py`, `artifacts.py`, `catalog.py`, `cli.py`, `instrumentation.py`, `metrics.py`,
  `resources.py`, `safety.py`, `sql.py`, `supervisor.py`, `synthetic.py`, `worker.py`.
- Under `tests/diagnostics/remediation_profiling/`:
  `test_artifacts_cli.py`, `test_live_contracts_offline.py`, `test_metrics.py`,
  `test_supervisor.py`, `test_synthetic.py`.

## PROF-01.1 regression coverage and realized offline gate â€” 2026-12-04

PH-F001 is covered by deterministic supervisor cases and real Windows subprocess tests:
delayed/missing handshake, unreleased barrier, slow/failed monitoring acquisition, startup
timeout/cancellation, initial process/system-memory rejection, launcher exit before handshake
and while a started worker remains alive, parent-monitor failure, normal accounting drain,
last-job-handle close, verified termination and an independent second lease contender.
Interrupted/unknown ownership is preserved rather than automatically removed; the live
lease is retained if either tree or native-worker termination proof is uncertain.

PH-F002 covers sampled working-set/private-byte violations; native lifetime peaks with
lower current working sets; final-worker-only and post-exit-only violations; sticky earlier
violations; simultaneous wall/native-peak violations; unavailable/invalid final counters;
finalization wall expiration and successful reconciliation. Private-byte maxima remain
observations, not claimed exact transient peaks.

PH-F003 covers parent/worker archive disagreement, archive/diagnostic changes during work,
pre-import byte binding, changes at the final preseal boundary, historical synthetic matches,
completed review-required evidence, partial/missing measurement artifacts, tampered or
incomplete prior-profile inventories/receipts, absent termination proof, provenance mismatch,
resource flags contradicted by native observations, recomputed semantic differences and an
explicitly reviewed valid synthetic proof set. Engine/network/PlayerStore tripwires remain.

Final new output directories (relative to this worktree):

- `tmp/prof011-preflight-release`: PREFLIGHT_PASS, exit 0.
- `tmp/prof011-self-test-release`: COMPLETE_MATCH, exit 0; all three fresh workers verified
  monitored startup, native/tree termination, resource reconciliation, every custody boundary
  and unchanged semantic output. Its 41 public substantive artifacts verify against the
  sealed inventory. No-database progression eligibility is false.
- `tmp/prof011-regression-release`: retained local regression logs.

The original `tmp/prof01-reviewed` and `tmp/self-test-reviewed` artifacts remain unchanged.
Earlier PROF-01.1 smoke/intermediate directories are preserved, including an incomplete run
that exposed the shutdown-accounting race; they are not accepted or reused for progression.
The release run was a separately invoked offline acceptance after the fixes; no live
workload or automatic live retry occurred.

| Gate | Final PROF-01.1 result |
| --- | --- |
| Focused profiling harness | 126 passed (previous 61) |
| Remediation | 711 passed, 21.52s |
| Synchronization | 104 passed, 0.31s |
| NFLverse ingestion | 189 passed, 0.81s |
| Full pytest | 4124 passed, 1 known joblib warning, 73.43s |
| Entire-worktree Ruff | All checks passed |
| Focused format check | 24 files already formatted |
| PowerShell runbook syntax | 5 blocks parsed successfully; no live commands executed |
| Diff whitespace check | Passed |

The known warning remains joblib's Windows physical-core detection fallback to logical
cores. No environment change or dependency installation was made. Archive checks before and
after acceptance matched all nine pinned objects and the inventory. Original checkout/draft/
index/stash/other worktrees were preserved. Production, migrations, measurement wrappers,
SQL allowlisting and business fingerprint algorithms are unchanged.

The noisy synthetic triplet elapsed times were 2.620849200 / 2.647315700 / 2.696992300s
(unwrapped/minimal/detailed), including common startup/custody/monitoring costs. Detailed
minus unwrapped was 0.076143100s (ratio 1.029052835); this is not a live overhead estimate.
The earlier PROF-01 timing observations above remain historical, not replaced by these.
Local receipts record the reviewed parent HEAD and actual working-file byte hashes; the
delivery commit is checked against those bytes. This is not live semantic equivalence.

The hardening delta contains exactly these 16 files:

- `docs/player_identity_remediation_resource_profiling_v1.md`
- Under `src/nfl_quant/diagnostics/remediation_profiling/`: modified `artifacts.py`,
  `catalog.py`, `cli.py`, `resources.py`, `supervisor.py`, `worker.py`; added `completion.py`
  and `lifecycle.py`.
- Under `tests/diagnostics/remediation_profiling/`: modified `test_artifacts_cli.py`,
  `test_metrics.py`, `test_supervisor.py`; added `conftest.py`, `helper_lifecycle.py`,
  `test_completion_custody.py`, `test_windows_lifecycle.py`.

During the historical PROF-01.1 gate, zero PostgreSQL connections, database mutations,
production behavior changes, external evidence retrieval or live profiling were performed.
Subsequent live runs are accepted separately in the results document. CRD-F012/F013 remain
OPEN; no optimization or operational apply was implemented. CP3.3b.8B.2 has not begun.
