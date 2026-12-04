# Resource Profiling & Bottleneck Attribution V1 — PP-03 CP3.3b.8B.1

Status: measurement harness, PROF-01 only. CRD-F012 and CRD-F013 remain **OPEN**.
No operational apply, optimization, ingestion, schema change, external retrieval, or live
profiling is part of this implementation gate. No new packages are required.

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

The parent serially spawns workers with the current interpreter and worktree `PYTHONPATH`.
On Windows the venv launcher PID may differ from the worker PID: a private worker handshake
identifies the actual Python process. Parent samples include the counter PID. Child stdout
and stderr are discarded; safe structured outcomes are persisted instead of raw exceptions.
No-driver modes install engine construction, engine connection, socket and PlayerStore
tripwires. They neither resolve database settings nor construct a database engine.

Each live invocation must supply **all four** limits: `--wall-seconds`, `--process-mib`,
`--available-mib`, `--sample-ms`. Finite positive values are required, sample interval is
10–10000 ms, and at most 100000 nominal samples are allowed. These are operator-selected
diagnostic safeguards, **not accepted production performance budgets**. The memory guard
checks working set and private bytes. Sampling cannot guarantee capture of every transient
spike. No-DB synthetic defaults are 60 seconds, 2048 MiB process, 64 MiB available floor,
25 ms sampling; those values must never be inferred as live acceptance thresholds.

The parent detects wall/memory/floor violations, signals cooperative cancellation, allows
0.5 seconds for cleanup, terminates the actual worker if needed, waits up to five seconds,
and verifies termination. An unknown/unverified worker or monitor failure cannot be a
completed measurement. No partial report is authoritative: `profiling_summary.json` and
the parent's `measurement_status.json` must both say `complete: true`. A terminated worker
may leave diagnostic fragments or a report produced before the guard decision; those are
incomplete evidence. No expensive fallback or retry occurs.

## Exact accepted call path and observable boundaries

`discovery.discover` validates scope, then:

1. `evidence.load_evidence` → checked local bytes → parse/structured records →
   `identity_projection`/record fingerprints → identity indexes; `record_identifiers` and
   `relevant_identity_records` expand the external closure.
2. `engine.connect` → REPEATABLE READ transaction → READ ONLY → unchanged 15s statement
   and 2s lock timeouts → `SHOW` verification of read-only and isolation.
3. `synchronization.source.load_inputs` → RUN_SQL/ROWS_SQL →
   `verify_player_stats_raw` → `adapt_player_stats`/`semantic_hash` (including accepted
   signed-zero compatibility) → all MAPPINGS_SQL/PLAYERS_SQL → weekly/snapshot direct
   DEPTH_SQL → weekly/snapshot reverse DEPTH_SQL → dedup/`adapt_depth_chart` validation
   → compact crosswalk projection → GAMES_SQL/TEAMS_SQL.
4. `synchronization.plan.build_plan` → source grouping/game-team diagnostics → ordered
   crosswalk and forward/reverse/owner indexes → full candidates → candidate filtering →
   relevant identity inventory → snapshot construction/hash → final normalization and
   synchronization fingerprint. `hashing.canonical_json` performs existing normalization,
   serialization, UTF-8 encoding and SHA256 via `build_source_record_hash`.
5. `crosswalk.investigate` → `repository.aliases`, `depth_records`, `bounded`, PLAYERS
   → external closure fixed point. `dependencies.discover_dependencies` → FK catalog,
   quoted scoped FK counts, RLS visibility → `reachability.prove_empty_statistics_path`.
6. `dependencies.raw_references` → six basic RAW aggregates →
   `pbp_references.inspect_pbp` → existing 2000-row keyset queries/savepoints → field
   states/eligibility/occurrence/version/play accounting and accepted diagnostics.
7. Connection closes. Candidate-local `crosswalk.connected` → `classification.classify`
   (including existing evidence assertions) → compact report normalization → existing
   discovery digest. Diagnostic validation/comparison/output follow outside that snapshot.

Source inspection establishes this call graph and its materialization boundaries; it does
**not** establish which boundary dominates time or memory.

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
Q_FK_COUNTS, Q_RLS, Q_RAW_1…6 and Q_PBP_KEYSET. It records component, relations, pagination,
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
repaired or forced to match. Review before proceeding. A later same-current-state baseline
versus profile comparison is also needed to attribute differences to instrumentation rather
than historical drift. A match never authorizes operational apply.

## Artifacts and completion

Every invocation requires a **new** output directory. Existing directories/files are rejected,
and output under the acceptance archive or tracked repository content is forbidden.
Default output is ignored `tmp/profiling-<uuid>`. Nothing overwrites an archive.

Root: `preflight.json`, `environment.json`, `profiling_summary.json`, `artifact_inventory.json`;
self-test adds `self_test.json` and unwrapped/minimal/instrumented directories.
Each worker has `stage_metrics.json`, `memory_samples.json`, `sql_summary.json`,
`pbp_batch_metrics.json`, `semantic_comparison.json`, `discovery_report.json`,
`query_inventory.json`, `worker_result.json`, `measurement_status.json` where reached.
The inventory records sizes/SHA256s of all completed artifacts except its own
self-referential checksum and private `_` IPC files. Synthetic evidence is local fixture
data only. No full synchronization artifact or RAW inventory is produced.

Console output is compact PASS/INCOMPLETE plus mode/output location. A live PASS means a
completed **measurement**, not accepted semantic equivalence; inspect the comparison.
Any failure, unverified termination, partial artifact, guard violation, semantic difference
or missing protection is a stopping condition. Do not retry automatically or increase
timeouts/caps. The targeted mode requires an explicit completed-profile path, review
confirmation and `pbp-batches`; it repeats the accepted full scope under the same original
PBP bounds and operator budgets. It is not a PBP-only alternative resolver or optimization.
Read-only EXPLAIN without execution may be proposed after reviewing measurements; query
plans are not collected here and EXPLAIN ANALYZE is never automatic.

## PowerShell runbook

Use the reviewed isolated worktree and existing root venv. Run batches separately and
review artifacts before the next batch. PROF-02/03/04 require later explicit authorization;
the commands below are prepared instructions, **not executed at this checkpoint**.

Common setup (no database access):

```powershell
$Root = 'D:\PycharmProjects\NFLQuant'
$Worktree = Join-Path $Root 'tmp\pp03-resource-profiling-v1'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Cli = Join-Path $Worktree 'scripts\diagnostics\profile_player_identity_remediation.py'
$Archive = Join-Path $Root 'outputs\player_identity\acceptance\cp3363'
$env:PYTHONPATH = Join-Path $Worktree 'src'
Set-Location $Root
```

### PROF-01 — no-database provenance and instrumentation

Prerequisites: accepted git objects, all nine archived files, Windows native counters, existing
root venv. The default invocation is also preflight. Outputs below must not already exist.
Expected: `PASS preflight`, `PASS self-test`, complete summaries, three semantically equal
synthetic workers. Any INCOMPLETE/nonzero exit stops this gate.

```powershell
$Prof01 = Join-Path $Worktree ('tmp\prof01-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli preflight --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Prof01
if ($LASTEXITCODE -ne 0) { throw 'PROF-01 preflight failed' }
$SelfTest = Join-Path $Worktree ('tmp\self-test-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli self-test --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $SelfTest
if ($LASTEXITCODE -ne 0) { throw 'Synthetic instrumentation gate failed' }
```

### PROF-02 — future fresh baseline

Prerequisites: reviewed PROF-01 artifacts and explicit live authorization. Choose limits
for this diagnostic execution; these prompts deliberately provide no accepted live budget.
Expected: measurement complete, verified protections/termination and reviewed comparison.
Stop on any incomplete or differing surface; preserve all artifacts.

```powershell
$Wall = [double](Read-Host 'Diagnostic wall budget in seconds')
$ProcessMiB = [double](Read-Host 'Diagnostic process memory budget in MiB')
$AvailableMiB = [double](Read-Host 'Minimum available system physical memory in MiB')
$SampleMs = [double](Read-Host 'Diagnostic sampling interval in milliseconds')
$Limits = @('--wall-seconds', $Wall, '--process-mib', $ProcessMiB,
            '--available-mib', $AvailableMiB, '--sample-ms', $SampleMs)
$Baseline = Join-Path $Worktree ('tmp\prof02-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli baseline --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Baseline @Limits
if ($LASTEXITCODE -ne 0) { throw 'PROF-02 incomplete: review artifacts; do not retry' }
```

### PROF-03 — future stage profile

Prerequisites: completed/reviewed PROF-02, resolved stopping conditions, explicit authorization,
operator-confirmed budgets and no concurrent profiling workload. Fresh worker, same accepted
scope, same timeouts/caps. Review stage/query/memory/PBP metrics and comparison; do not infer
causation solely from one inclusive timer or native lifetime peak.

```powershell
$Profile = Join-Path $Worktree ('tmp\prof03-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli profile --repo-root $Worktree --settings-root $Root `
  --archive-root $Archive --output $Profile @Limits
if ($LASTEXITCODE -ne 0) { throw 'PROF-03 incomplete: review artifacts; do not retry' }
```

### PROF-04 — future explicitly selected bounded diagnostic

Prerequisites: completed PROF-03 and human review of its metrics/comparison; explicit later
authorization to investigate PBP batch variability under the unchanged accepted scan cap.
`--review-confirmed` records the operator assertion; it is not inferred from elapsed time.
No arbitrary SQL/query-plan execution is supported. Stop on any incomplete run or unexplained
semantic difference; do not implement optimizations in this batch.

```powershell
$Targeted = Join-Path $Worktree ('tmp\prof04-' + [guid]::NewGuid().ToString('N'))
& $Python $Cli targeted --diagnostic pbp-batches --review-confirmed `
  --reviewed-profile (Join-Path $Profile 'profiling_summary.json') `
  --repo-root $Worktree --settings-root $Root --archive-root $Archive `
  --output $Targeted @Limits
if ($LASTEXITCODE -ne 0) { throw 'PROF-04 incomplete: review artifacts; do not retry' }
```

## Hypotheses and decision boundary

Source code retains complete pinned observations while selecting copied appearances, all
canonical mapping/player inventories, deduplicated physical depth rows and compact crosswalks.
The synchronization planner builds complete candidates/snapshots before compact discovery.
Repeated normalization/serialization and keyset PBP SQL/driver/Python processing are possible
contributors. Their time/memory contribution is **unverified**, not a bottleneck finding.

Historical reference only: discovery 344.874/344.388 seconds; process peak working sets
8239.09/8244.72 MiB; RAW references 230.506 seconds. Historical PBP: 408647 versions,
48 registered fields, 70 occurrences (41 event, 29 derived), 41 versions/plays matched;
cap 500000. Eight selected candidates, 17 appearances, all blocked, zero mutations.
These are not current-state invariants, resource budgets, or proof of a memory leak.

CRD-F012 root cause is **NOT ESTABLISHED**. CRD-F013 optimization is **NOT IMPLEMENTED**.
No index, streaming, representation, hashing or incremental inventory redesign is accepted
here. Future changes require separate review and semantic/fingerprint equivalence evidence.
Operational apply remains **NOT AUTHORIZED**. CP3.3b.8B.2 and 8C have not begun.

## Realized PROF-01 validation — 2026-12-04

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
notices are not whitespace-check failures. The new files have intent-to-add entries for
reviewable unstaged diffs; no implementation content was staged, committed or pushed.
Original draft bytes, staged empty blob, branch/HEAD, stash and other worktrees were
preserved. Accepted production/migration files were not modified. PROF-02/03/04 were
**NOT EXECUTED**. No operational database mutation or apply occurred.

## Implementation file inventory

All 19 additions are confined to this isolated worktree:

- `docs/player_identity_remediation_resource_profiling_v1.md`
- `scripts/diagnostics/profile_player_identity_remediation.py`
- Under `src/nfl_quant/diagnostics/remediation_profiling/`:
  `__init__.py`, `artifacts.py`, `catalog.py`, `cli.py`, `instrumentation.py`, `metrics.py`,
  `resources.py`, `safety.py`, `sql.py`, `supervisor.py`, `synthetic.py`, `worker.py`.
- Under `tests/diagnostics/remediation_profiling/`:
  `test_artifacts_cli.py`, `test_live_contracts_offline.py`, `test_metrics.py`,
  `test_supervisor.py`, `test_synthetic.py`.
