# Discovery Memory Optimization V1 - MEM-01 technical design

Status: **MEM-02A frozen; MEM-02B.1 accepted offline (REC-07 PASS); publication preparation only**. Audit/design date: 2026-12-04.
This document preserves PP-03 CP3.3b.8B.1-M / MEM-01 and records authorized MEM-02A
implementation/offline verification. Section 21 records MEM-02B implementation and protected
offline QA; MEM-02C, live MEM-03/MEM-04 execution, identity writes and operational apply
remain unauthorized.
CRD-F013 remains OPEN; PBP optimization is a separate workstream, not started here.

## 1. Objective, scope and repository provenance

Reduce discovery/synchronization source-loader peak memory while preserving complete
source populations, full-row integrity, outputs and business fingerprints. Propose bounded
initial depth retrieval and fewer simultaneous full-row containers. No synchronization,
planner, RAW statistics, hashing, PBP, schema, ingestion, lock or concurrency redesign.

| Provenance | Exact value |
| --- | --- |
| Repository / merged PR | SpookyAli/NFLQuant / #50, verified merged/closed |
| Accepted PR head | `7b0b8d114bbd5c3730d9f0b782057c8f9474bbac` |
| Verified remote main / new HEAD | `5237d85045a4138764ed06fc67b3eaa6aa67ca26` |
| Merge parents | `cf8e41d3872ba7303f0676462ee44b21809c644c`, `7b0b8d114bbd5c3730d9f0b782057c8f9474bbac` |
| Accepted head and merge tree | Both `f3743b01823d07d8ee2c0f5772c5646ccedee790`; empty tree diff |
| Original measured implementation | `575ce5ed7d464fc4632a3301f65b325ecbe9e644` |
| New branch | `feat/player-identity-remediation-memory-optimization-v1` |
| New worktree | `D:\PycharmProjects\NFLQuant\tmp\pp03-memory-optimization-v1` |

Remote main matched the required merge before fetching; branch/path were absent before
creation. The original checkout was not switched/reset/cleaned. References below identify
this exact merge tree. Repository-relative paths resolve under the absolute worktree above;
line references are verified baseline lines, not future candidate line numbers.

## 2. Frozen evidence custody and engineering reference

Read [accepted design/runbook](player_identity_remediation_resource_profiling_v1.md) and
[accepted results/inventory](player_identity_remediation_resource_profiling_v1_results.md).

| Frozen object | Path or SHA256 |
| --- | --- |
| Profiling archive root | `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp338b1_profiling_888f3edd51c54cf9b586a031d7a22e20` |
| acceptance_inventory.json | `00f308a66b218ced6b616e233a2baaf487465ad87d45998be3a7e532978c3841` |
| offline_acceptance.json | `ce2de5104e69fb1ded2385ca2a8470588eb5d4e04c34f1662e0fbf8b906c87ca` |
| Historical archive root | `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp3363` |
| Historical archive_inventory.json | `545dc63bc46a242473d10c84f30a15ff7153d5ea6827211e31e4a41e283ce83a` |

All 33 profiling entries passed exact containment, size and SHA256 checks, including the
independently pinned derived receipt. All nine historical targets passed accepted archive()
validation. Accepted verify_inventory(), seal digest recomputation, verify_prior_profile()
and semantic_compare() passed under existing no_database() engine/connection/PlayerStore
and network tripwires. Both live reports match both historical reports, ignoring only
created_at. No engine, connection, discovery, retrieval or replacement evidence was created.
Execution-time runtime byte bindings were verified in the preserved profiling worktree.

The new checkout has 15 EOL-only differences across the accepted/diagnostic source inventory
relative to execution-time files. LF-normalized source contents match exactly; this is not
a merge-tree divergence. Historical byte hashes/HEADs remain unchanged. Future benchmark
arms must bind their actual raw checkout bytes separately, not replace historical hashes
with normalized hashes.

| Accepted detailed profile | Value |
| --- | ---: |
| Discovery / overall wall | 349.9818s / 354.3585660s |
| Native peak working set | 8239.44531 MiB |
| Sampled private peak | 8747.75781 MiB |
| Highest sampled working set | 8234.03125 MiB, DISCOVERY / LOAD / S09 |
| LOAD / S08 / S09 wall | 74.9444s / 15.8746s / 16.4115s |
| S10 / S13 wall | 22.0562s / 29.7100s |
| Independent PBP batch wall | 242.4209s |
| Weekly / snapshot direct | 36,003 / 965,732 |
| Direct total | 1,001,735 |
| Weekly / snapshot reverse | 36,003 / 965,871 |
| Reverse total / unique physical records | 1,001,874 / 1,001,874 |
| Consumed query rows / additional reverse records | 2,003,609 / 139 |

Historical source scope: source 1; selections 2024:53, 2025:54, 2026:57; 45,782 selected rows,
2,750 selected GSIS IDs, 6,338 players, 9,819 mappings, eight pending identities and 17
unmapped appearances. All eight candidates remain BLOCK. These are engineering references,
not production invariants. Attribution supports overlapping full direct/reverse materialization
and simultaneous retained representations. Exact object allocations were not measured;
working-set differences do not establish exact reclaimable bytes or a memory leak.

## 3. Source audit and caller inventory

Aliases below refer to exact paths and baseline lines:

| Alias | Repository path / relevant lines |
| --- | --- |
| S | src/nfl_quant/core/players/synchronization/source.py:41-59, 85-96, 99-121, 124-270 |
| P | src/nfl_quant/core/players/synchronization/plan.py:19-25, 29-112, 191-217, 239-279 |
| V | src/nfl_quant/core/players/synchronization/service.py:28-38, 51-69, 113-158 |
| D | src/nfl_quant/core/players/remediation/discovery.py:24-95, 109-294 |
| R | src/nfl_quant/core/players/remediation/repository.py:5-7, 30-35, 48-87 |
| C | src/nfl_quant/core/players/remediation/crosswalk.py:11-58, 61-99 |
| A | src/nfl_quant/ingestion/nflverse/depth_chart_contract.py:36-96 |
| H | src/nfl_quant/ingestion/hashing.py:11-62 |
| Q | src/nfl_quant/diagnostics/remediation_profiling/sql.py:38-100, 149-318, 320-361 |
| I | src/nfl_quant/diagnostics/remediation_profiling/instrumentation.py:9-134 |

A tracked-repository-wide search over every git ls-files text file found load_inputs:
32 occurrences/19 files; DEPTH_SQL:14/7; depth_sql:2/1; adapt_depth_chart:30/10;
build_plan:63/18. Counts precede this new document. Import identities separate homonyms.
The appendix lists every matching baseline path/line, including documentation and homonyms.

| Actual caller / alias surface | Invocation and implications |
| --- | --- |
| V imports S.load_inputs:9 | preflight:38; current_plan:29, called before/after writes at 63/141 |
| V imports P.build_plan:8 | Builds complete current plan at 30/38, including apply validation |
| D direct imports:7-8 | S.load_inputs:62, P.build_plan:63; filter applies downstream, not to loader seeds |
| synchronization/__init__.py:3-5 | Re-exports apply_plan/preflight, not load_inputs/build_plan |
| scripts/core/sync_player_identities.py:7-8,77-109 | CLI apply_plan:92 or preflight:94; owns engine disposal; approvals unchanged |
| scripts/core/discover_player_identity_remediation.py | Calls D.discover; imports only selection checking from S |
| R:5,50-54 | Imports DEPTH_SQL tuple for separate bounded closure queries |
| C:11-43; D:69-95 | Fixed-point closure/dependencies in D's read snapshot, distinct from initial loader |
| I:50-52,65,67-68 | Patches D's imported load_inputs alias with wrapped S function; patches D.build_plan and both S/R adapt_depth_chart aliases |
| Q:41,58-61,264-269 | Dynamic S import, SQL identity recognition; first two LOAD depth calls direct, next two reverse even if ESPN empty |
| profiling/synthetic.py:163-204 | Dynamic S import and statement identity matching, including DEPTH_SQL |
| synchronization tests | conftest.py:10,188-197,273 uses module aliases, identity-based fake, preflight; test_preflight.py:7,44,52 calls S directly; test_depth_bind_typing.py:7,12-46 checks binds, four calls/parameters/conflicts |
| remediation tests | conftest.py:16-33 dynamically loads synchronization fixtures as synchronization_fixtures and re-exports/subclasses Engine/Result; compatibility affects both suites |
| profiling tests | test_synthetic.py:29-51 checks/restores D.load_inputs alias and wrapped equivalence; 100-105 uses RUN_SQL; live-contract tests patch engine construction |
| Depth ingestion | src/nfl_quant/ingestion/nflverse/depth_charts.py:15,81 calls A, not S; writer remains unchanged |

Feature availability/QB repositories have different load_inputs functions. The remediation
planner.build_plan used by scripts/core/plan_player_identity_remediation.py and planner/
approval tests is not P.build_plan. No other production import/re-export of S.load_inputs
or S.depth_sql was found. Unrelated test patches of homonymous feature loaders are excluded.

### Call graph and transaction contexts

Discovery CLI -> D.discover -> protected snapshot -> S.load_inputs -> P.build_plan ->
C.investigate/R.depth_records -> dependencies/RAW/PBP -> classification -> compact report.
Sync CLI -> V.preflight OR V.apply_plan -> V.current_plan -> S.load_inputs/P.build_plan.

| Entry | Source-proven transaction contract |
| --- | --- |
| V.preflight:33-38 | connect, REPEATABLE READ, explicit begin, SET TRANSACTION READ ONLY; no local timeout setup here |
| D.discover:46-67 | REPEATABLE READ, begin, READ ONLY, statement_timeout 15s/lock_timeout 2s, SHOW verification; loader ValueError becomes SOURCE_INTEGRITY_FAILURE |
| V.apply_plan:51-63,141 | READ COMMITTED + begin; PlayerStore advisory transaction lock before reads; rebuild before and after identity writes; audit/effects atomically commit or roll back |
| V.current_plan:28-30 | Owns no transaction; inherits connection/isolation; must not impose READ ONLY or a new snapshot |
| R/C closure | D's existing snapshot, separate 10,001-fetch/10,000-accepted caps; not a replacement for initial depth loading |
| Harness | Same D under psycopg session read-only/RR protections; synthetic fakes under tripwires |
| Direct tests/Python calls | S accepts a connection and owns no transaction; repository callers are audited, unknown external callers cannot be disproved |

src/nfl_quant/core/players/identity.py:23-29 owns PlayerStore's shared advisory lock.
src/nfl_quant/db/engine.py:9-18 constructs the configured engine/pool pre-ping without
setting loader isolation/streaming. Preserve all ownership. MEM-02 must cover apply as well
as read-only discovery, using synthetic/disposable infrastructure; never operational apply.

## 4. Materialization and lifetime inventory

Source-proven means an explicit reference/container/consumer, not measured allocation bytes
or guaranteed allocator release. Shallow copies duplicate containers, share nested objects.
RowMappings retain underlying values/metadata; driver buffering can coexist but its bytes
were not attributed. U below means unique era/physical-ID keys.

| Structure / creation | Population, representation and ownership | Last consumer / present lifetime | Early-release boundary and integrity restriction |
| --- | --- | --- | --- |
| loaded S:128,170 | One entry per distinct run; partitions/full all_rows lists, including unselected seasons, RAW payloads retained | Membership checked once, reused at 187; local through return | Only after final run reuse; statistics optimization deferred |
| all_rows S:146,187 | Full run mappings().all(); driver buffers may coexist; last local plus loaded references | Count/grain/partition/provenance/RAW checks and season slicing; through return | Cannot discard before full verification; unchanged in MEM-02 |
| selected rows S:190 | New outer dict per selected appearance, shared nested raw_payload and scalars, not deep RAW copies | Seeds/game selection, returned inputs, P descriptors; D retains inputs in its frame | Payload still needed; no statistics projection/release change |
| mappings/players S:191-192 | Full mapping dict list/player ID list; shallow mapping copies | P global ownership/alias inventories and identity state | Cannot narrow to selected remediation candidates |
| gsis_ids S:193 | Sorted unique non-null IDs; new containers reference source strings | All four initial depth queries | Stable complete seed until retrieval ends |
| direct S:196-202 | Full RowMapping list from both direct all() calls, retaining RAW | ESPN extraction/evidence initialization 203-204; stays through return unnecessarily | Replace list with incremental evidence plus complete ESPN set; retain full physical evidence |
| espn_ids S:203 | Sorted unique non-null IDs from every direct row | Both reverse queries | Gather all direct rows, including overwritten physical repeats, before reverse starts |
| evidence S:204,213-216 | Era/ID -> full row; initially shares direct row objects; reverse replaces values | Full reverse consistency, then sorted validation/projection 218-244; through return | Keep one full row per key; release only after comparisons/final validation |
| reverse collections S:206-212 | Full per-query all() lists overlap direct rows; driver buffers/evidence/direct coexist | Loop exhaustion; last row binding can survive | Named cursor/bounded batches with explicit closure; retain required evidence |
| temporary dict comparisons S:214 | Two shallow per-comparison dicts; nested RAW referenced, recursively compared, not deep copied | One expression | Keep exact equality; no proved major retained-byte saving from removing these |
| adapter rebuilt A:72-95/S:223 | Projected dict, normalized RAW containers, semantic/hash strings/UTF-8 intermediates | Hash/GSIS/ESPN checks, overwritten next row; last result local | Per-record only; do not collect adapter results; helper frame can end afterward |
| crosswalk S:217-244 | New seven-scalar-field dict per unique row, no RAW or clocks; values can be shared | Returned input/P normalization/indexes | Full evidence cannot be replaced before duplicate/RAW checks; retain ordering |
| normalized crosswalk P:19-20,93 | Recursive list/dict copies plus sorted canonical JSON; input list remains reachable | Indexes, candidates, snapshot, final normalization | O(U) planner cost is deferred, not removed by bounded retrieval |
| crosswalk indexes P:96-112 | Lists/dicts reference normalized records; candidate reverse=ordered(...) copies again | Global candidate/conflict and relevant-identity construction | Do not compute only filtered candidates; conflicts outside filter matter |
| refs/snapshot P:35-57,191-217 | Compact statistics refs/descriptors; snapshot shares crosswalk and orders run/ref/game/team lists | Snapshot hash and plan normalization | Exact snapshot required; no full RAW statistics in snapshot |
| normalization/hashing P:239-279/H:11-62 | Recursive copies of repeated branches, JSON string + encoded bytes; no identity memoization | Complete returned plan; D sync, V current/after plans retain it | Unchanged; apply can retain approved/current/after plans simultaneously |

Current direct and evidence containers initially share rows, not two deep copies. Reverse
materialization can create a second full representation; replacing evidence leaves old rows
alive in direct. Removing that ownership and bounding retrieval is isolated. The retained
map is still O(U * full-row size), so constant-memory discovery is not claimed. Source proves
coexistence; it does not assign exact bytes to Python objects, libpq or JSON buffers.
R.bounded:30-35 uses fetchmany(10001) and rejects over 10000 accepted rows, but without
server-side options that is an application consumption cap, not proof of bounded driver
buffering. Preserve that closure contract in MEM-02; query-local options prevent accidental
change of the shared DEPTH_SQL consumers. It is not the measured initial S09 materialization
and is not silently included in this optimization.

## 5. Accepted semantic and integrity contract

### Pinned statistics and canonical context

S:124-190 validates positive IDs, distinct selected seasons, successful nflverse/
player_stats_weekly runs for the source, aware ordered run clocks, nonempty distinct run
partitions, full observation count equal to positive records_extracted, observation source/
run/partition provenance and aware observation clocks. It verifies full RAW projections/
hashes, rejects duplicate (partition, source_game_id, source_player_id), requires every run
partition represented, then selects explicit season slices. Shared selected runs are verified
once. S:99-121 preserves the established statistics racr signed-zero compatibility without
mutating payload/hash; its counter remains selected-appearance based. Full mappings/players,
game/team context, source appearances and diagnostics are unchanged. No statistics optimization.

### Direct/reverse depth membership and physical identity

S:41-59 selects d.*, run_parameters, run_finished_at and literal era. Preserve source equality
on both sides of the ingestion-run join, dataset depth_charts, succeeded status, non-null
finished_at, and exactly GSIS IN seed OR ESPN IN seed. Both expanding parameters remain
String-typed. Empty lists compile to false textual empty-set expressions. SQL NULL cannot
match IN, but null GSIS may match ESPN. Seed construction excludes None, not non-null empty
strings; do not silently trim/normalize them differently.

Direct phase executes weekly then snapshot with complete selected-stat GSIS and empty ESPN.
After both finish, derive sorted unique non-null ESPN from every direct row. Reverse phase
executes weekly then snapshot with the SAME GSIS OR that ESPN set, including GSIS IDs absent
from statistics. No latest-only, selected-season-only, eight-candidate-only or new recursive
expansion. R/C separately performs recursive closure and must remain unchanged.

migrations/versions/0012_create_qb_starter_context.py:90-130 establishes per-table BigInteger
identity primary key raw_depth_chart_id, non-null JSONB, source/run FKs, uniqueness on
(source_id, source_partition_season, source_record_hash), weekly <=2024 with matching season,
and snapshot >=2025. Existing indexes cover run and era-specific team/date lookup; no new
identifier index or query-plan conclusion is implied. 0002_create_meta_tables.py:91-98,
197-200 establishes ingestion_run PK uniqueness, so the join cannot multiply physical rows
under supported constraints. This is migration source inspection, not live DDL verification.

Physical identity is (era, raw_depth_chart_id); IDs may overlap across tables. Each query
orders its PK ascending. Final sorted(evidence) orders lexical era then ID, i.e. snapshot
before weekly, not phase order. Unexpected same-key direct repetitions are currently last-wins
WITHOUT comparison; ESPN seeds still include every direct occurrence. Every reverse repetition
compares against the current retained row then replaces it. Do not strengthen direct duplicate
handling or assume schema uniqueness makes synthetic invalid-input behavior irrelevant.

### Full-row equality, RAW validation and failure order

Keep exactly the existing reverse comparison/error AND unconditional assignment:

```python
# Accepted existing rule, not a proposed implementation.
if key in evidence and dict(evidence[key]) != dict(row):
    raise ValueError("Depth-chart evidence changed during discovery")
evidence[key] = row
```

Equality covers all columns, RAW payloads, run parameters/finished clocks, projections,
source hashes and observed/ingested clocks. Hashes omit some metadata/clocks and cannot
replace this. Python mapping equality ignores dict key order, recursively compares JSON,
distinguishes missing keys from null and preserves list order. It may equate 1/1.0, False/0,
-0.0/0.0, or aware datetime representations of the same instant. Do not type-tag, normalize,
introduce tolerance or change malformed/nonfinite-value behavior before comparing.

Offline design probes under tripwires confirmed all three numeric mapping pairs are
Python-equal but have DIFFERENT existing canonical SHA256 values. A new digest is therefore
not an equivalent comparator. Retaining the first equal duplicate is also unproved: the
last RAW numeric representation can determine whether final adapter hash verification
passes. Preserve last-row replacement and the same final sorted validation pass. Early
validation can reject a direct row that current last-wins processing would overwrite.

S:218-244 validates each final retained row: run_seasons partition membership, aware
run_finished_at, unchanged adapt_depth_chart(raw_payload, partition, observed_at), then
recomputed source_record_hash/GSIS/ESPN equality. A:63-96 retains legacy/snapshot required
fields, season/team rules, snapshot dt handling, observed clock awareness, extra-field hashing
and all failures. Depth RAW does not inherit the statistics signed-zero exception.

Crosswalk fields, including insertion order, remain exactly: era, raw_depth_chart_id,
source_partition_season, source_record_hash, ingestion_run_id, gsis_id, espn_id. Row order
remains sorted physical keys. All other load_inputs outputs remain unchanged. Validation
precedes games/teams exactly as before. Cursor errors may surface during fetch rather than
execute, but must abort/close/rollback through existing handlers, never return a partial
crosswalk/plan. Exact driver-error timing/text is not promised across retrieval mechanisms.

Proposed observable timing change requiring MEM-02 review: streaming interleaves retrieval
and evidence insertion instead of fully materializing each query first. Network/fetch faults
can therefore occur at a different consumption boundary. All SQL-projected keys are present
under the supported query shape; deliberately broken fake mappings missing era/physical ID
could raise during incremental insertion earlier than a later retrieval fault. Do not claim
identical precedence for arbitrary combined driver/structural failures. No new business
rejection is proposed: preserve all final data-validation rules/order, direct last-wins and
reverse conflict behavior. Future adversarial tests must distinguish this explicitly reviewed
retrieval-timing effect from an accidental validation-policy change.

## 6. Alternatives and selected MEM-02 approach

| Strategy | Expected memory/runtime effect | Semantic, compatibility and transaction risk | Changes/tests/diagnostics | Failure handling and unknowns |
| --- | --- | --- | --- | --- |
| A: genuine server-side cursors | Bounded client batches replace all(); full evidence still O(U). More FETCH round trips, conversion moves into consumption | Same four SELECTs/predicates; query-local options. Actual psycopg buffering, timeout and RC snapshot behavior needs DB proof | Source helper, versioned proxy/fakes; actual ServerCursor/fetch-size/close and differential output tests | finally-close; no fallback/retry. Row-count bounds do not prove exact driver bytes or server sort/work_mem |
| B: PK keyset pagination | Bounds ordinary client-buffered pages; many SELECTs and repeated OR/join work possible | SQL/binds change; READ COMMITTED snapshot per page may change membership; progress/duplicate policy changes invalid behavior | New per-era SQL/profiler matching; membership/concurrency/page tests | Strict cursor progress; no OFFSET; fail malformed pages. Snapshot and plan-cost uncertainty |
| C: incremental full-row evidence | Eliminates direct list; with A/B removes full reverse result containers. Complete ESPN set + one full row/key retained | Low only if direct last-wins, exact reverse compare/replace and final validation order remain | Source helper plus adversarial differential tests, logical lifetime counters/native measurements | Abort conflict; no first-wins/early adapter. Alone cannot bound driver/full-query buffers |
| D: early compact projection | Could release full RAW evidence, potentially further large savings | Highest risk: full equality/numeric semantics, last representative and failure precedence | Separately reviewed comparison representation/proof; new tests before code | Hash/IDs/seven fields insufficient; full retained comparison mapping defeats benefit; custom tree/spill adds contracts |

Preferred MEM-02 is **A + C**: unchanged four DEPTH_SQL objects/parameters, query-local
server-side results, internal fixed fetch size 2,000, complete ESPN set and one full evidence
map. It reduces overlap without new membership queries or a comparator. Fetch size is not
a CLI argument or population cap. This proposal does not promise the 30% target before measurement.

Alternative **B + C** is conditional if disposable tests show A cannot meet supported
transaction/driver/timeout requirements; it needs renewed review for SQL/visibility/failure
semantics. C alone is limited, not genuine driver bounding. D is conditional MEM-03. None
is implemented in MEM-01.

## 7. Installed API audit and boundedness proof

Installed versions were read locally: SQLAlchemy 2.0.54, psycopg 3.3.6. No settings resolution
or engine construction. The following paths are relative to
D:\PycharmProjects\NFLQuant\.venv\Lib\site-packages (package source, not repository files).

| Installed source | Audited contract |
| --- | --- |
| sqlalchemy/engine/base.py:1377-1425 | execute accepts keyword-only per-execution execution_options |
| sqlalchemy/engine/base.py:255 onward | Connection.execution_options mutates connection options in place; avoid persistent streaming settings |
| sqlalchemy/engine/base.py:1806-1811 | Core yield_per enables stream_results/max_row_buffer before execution context |
| sqlalchemy/engine/default.py:1761-1777 | Supported dialect + stream_results creates server-side cursor |
| sqlalchemy/dialects/postgresql/_psycopg_common.py:90-97 | Uses named DBAPI connection.cursor(ident) |
| psycopg/connection.py:232-264 | Named cursor selects server_cursor_factory; unnamed selects ordinary cursor; withhold default false |
| sqlalchemy/engine/default.py:1850-1891,1921,1949-1952 | TextClause follows text result setup/server buffered strategy; result-level automatic yield_per differs from non-text path |
| sqlalchemy/engine/cursor.py:1241-1259,1292-1308,1326-1353 | Initial prefetch and fetchmany(size) buffer handling; close releases buffer |
| sqlalchemy/engine/result.py:1040 onward | Result.yield_per controls result batching; cannot retroactively change an already client-buffered execute |
| sqlalchemy/engine/cursor.py:2278 onward | CursorResult.close handles partial cursor cleanup |
| psycopg/_server_cursor.py:65-98,117-129 | Named cursor declaration; bounded fetchmany; fetchall requests all; pipeline mode unsupported |
| psycopg/_server_cursor_base.py:102-183,195 onward | DECLARE/DESCRIBE, FETCH FORWARD N and CLOSE; failed transactions may require rollback rather than successful CLOSE |

fetchmany(2000) on an ordinary client-buffered result is insufficient. Result.yield_per alone
has the same limitation. Statement execution_options are possible, but unnecessary new
statement objects affect identity-based tests. Prefer execute(original_statement,
original_params, execution_options={stream_results:True, max_row_buffer:2000}) and explicit
mappings().fetchmany(2000). This avoids relying on automatic TextClause result yield_per.
Expanded typed binds remain unchanged, compiled before driver declaration. No raw-driver
SQL bypass or arbitrary cursor command path is introduced.

Source establishes a plausible supported path, NOT PostgreSQL verification. Future disposable
proof must observe actual cursor kind/name/non-withhold, exact SQL/binds, requested and returned
fetch sizes <=2,000, complete exhaustion/membership, initial prefetch and cleanup, with no
all/fetchall. Scale total rows at fixed batch size while separating growing evidence-map cost.
Mocks prove API usage only. Cursor/fetch counts cannot prove exact libpq/driver byte peaks or
bound PostgreSQL server sort/spill memory. Large individual RAW rows remain unbounded in bytes.

Keep cursor lifetime inside one phase/era and the caller transaction. Close before next query;
no WITH HOLD, autocommit, scroll, extra connection or isolation change. RR/READ ONLY and
apply's READ COMMITTED/lock/read-own-writes remain caller-owned. Test actual cursor snapshot
behavior across FETCH under RC; never silently upgrade apply isolation.

Keep all established statement/lock timeout VALUES unchanged. DECLARE/FETCH can change which
command incurs work and timeout: 15s is not a whole cursor-lifetime deadline. Parent 900s
wall guard remains independent. Test open/fetch timeouts and rollback; no timeout increase or
unbounded retry. Cancellation checks between fetches do not interrupt a blocked driver call;
SQL timeout and parent containment handle that. Close failure must remain failure, preserving
primary exception/context; aborted-transaction rollback/connection teardown cleans remote
resources. Local result.closed alone is not proof of remote CLOSE after transaction failure.

## 8. Proposed MEM-02 algorithm - unimplemented pseudocode

```text
load_inputs:
  leave statistics/mappings/players steps unchanged
  crosswalk = load_initial_depth_crosswalk(connection, source_id, gsis_ids)
  leave games/teams and all output surfaces unchanged

load_initial_depth_crosswalk:
  evidence = {}                 # full row per (era, physical ID)
  direct_espn = set()
  for statement in DEPTH_SQL:    # weekly then snapshot
    open query-local named result with original GSIS, empty ESPN parameters
    try:
      fetch batches <=2000 until empty:
        for row in batch:
          collect every non-null ESPN ID
          evidence[key(row)] = row        # accepted direct last-wins
        release batch container before next fetch
    finally: close result
  espn_ids = sorted(direct_espn)            # after BOTH direct eras
  for statement in DEPTH_SQL:              # weekly then snapshot reverse
    open query-local named result with SAME GSIS, complete ESPN set
    try:
      fetch batches <=2000 until empty:
        for row in batch:
          apply EXACT accepted full dict equality/error if key exists
          evidence[key(row)] = row        # accepted unconditional replacement
        release batch container before next fetch
    finally: close result
  validate final evidence in sorted(key) order with unchanged checks/adapter
  append exact seven-field compact rows
  return crosswalk                         # helper frame releases full evidence
```

Use helper-scoped finally/context ownership, not a generator that relies on GC to close
when the consumer fails. No all(), list(result), fetchall() or full-result container in the
helper/proxy. A current batch, library prefetch and prior loop-row reference can coexist;
promise O(batch) retrieval containers, not exactly one batch's bytes. Full evidence remains
until comparisons finish; adapters stay after reverse retrieval. Helper exit can release
full rows before games/teams because only compact records are then needed. This does not
guarantee immediate Windows page return. Planner/statistics and identity semantics stay fixed.

### B + C fallback design - not selected

Per era start after_id=None, with no initial lower-bound predicate. Subsequent pages use
unchanged SELECT/projections/run/identifier predicates plus raw_depth_chart_id > after_id,
ORDER BY raw_depth_chart_id, LIMIT 2000; typed expanding IDs retained. Never OFFSET. Advance
to final accepted key, strictly increasing. Sparse IDs are legitimate. Empty first page
means empty population; after a partial page request the terminal empty page too, making
exact-boundary exhaustion explicit. Check size/order/progress; never silently skip duplicates.

Under a stable snapshot and unique join, disjoint key intervals partition eligible rows.
Key gaps alone do not distinguish missing evidence from legitimate sparse IDs: completeness
requires snapshot guarantees and original/candidate full-population comparison, not cursor
arithmetic or an added count query. PK supports ranges/order but OR/join work may rescan/sort;
no EXPLAIN or index benefit is claimed. Additional round trips may regress runtime. RR can
support stable pages; RC applies a new statement snapshot per page unlike an original full
SELECT. Progress/duplicate rejection also changes malformed-result behavior. These explicit
fallback changes require review; they are not silent parts of preferred MEM-02.

## 9. Conditional MEM-03 decision boundary

Consider MEM-03 only after MEM-02 measurements show insufficient improvement or justify
remaining full-evidence cost. A shifted S13 peak does not authorize planner optimization.
Retained comparison data must cover every column, RAW/run metadata and clock with exactly
accepted Python equality and last-representative/final-validation semantics.

Full shallow mappings still retain nested RAW; canonical bytes/digests are not equivalent;
a custom equality tree plus validation state is unproved and may duplicate RAW; disk spill
adds I/O/custody/lifecycle contracts. No representation is accepted here. Early validation
can reject overwritten direct rows; stored hashes/identifiers/compact projections are
insufficient. MEM-03 requires a separately reviewed equivalence design before implementation.

## 10. Formal semantic invariant registry

Compare complete differential outputs, not only BLOCK labels. Exclude only existing
contract-defined incidental creation clocks (P.created_at and D.created_at); never strip
observation/ingestion/run/game/evidence clocks globally. Keep business versions and digest
algorithms fixed. Independently validate each arm's provenance; diagnostic identities need
not be equal between original and candidate.

| ID | Invariant | Validation mechanism / required evidence |
| --- | --- | --- |
| MI-01 | Exact pinned membership | Whole load_inputs equality on complete fixtures/disposable snapshots; membership/count/grain failures; live snapshot/coverage equality |
| MI-02 | Exact selected runs | Exact selections/runs/bind calls, including shared multi-season runs; pinned benchmark scope |
| MI-03 | Exact direct membership | Same per-era predicates/binds/order; complete physical-key comparison and logical query row reconciliation |
| MI-04 | Exact reverse membership | Complete GSIS OR direct ESPN, reverse-only/nonselected-GSIS cases and full physical population comparison |
| MI-05 | Exact GSIS seed | Sorted non-null selected IDs and four queries' parameters, no candidate narrowing |
| MI-06 | Exact ESPN seed | Every direct occurrence, including overwritten keys/null/empty; no recursive expansion |
| MI-07 | Era-aware physical identity | Cross-era same PK survives; per-era uniqueness/join proof; tuple-key ordering |
| MI-08 | Full-row duplicate consistency | Adversarial every-column/type/clock/null/repeat cases; same accepted error, replacement and validation precedence |
| MI-09 | RAW verification | Same adapter/projection/hash successes/errors, legacy/snapshot/additional fields; statistics signed-zero unchanged |
| MI-10 | Source/run eligibility | Exact source/dataset/succeeded/finished predicates and run provenance; invalid inputs cannot enter outputs |
| MI-11 | Partition validation | Same run_seasons/era/partition rules and full statistics slices; all rejection cases |
| MI-12 | Compact crosswalk ordering | Whole ordered seven-field crosswalk and field insertion order, not set-only equality |
| MI-13 | Full synchronization plan | Whole filtered/unfiltered plan except created_at; global counts/diagnostics/relevant identity state; exact existing plan_fingerprint |
| MI-14 | Source snapshot fingerprint | Whole snapshot equality plus existing hash recomputation; original/frozen reference equality where applicable |
| MI-15 | Discovery fingerprints | Accepted validate_discovery and available embedded digest recomputation; exact snapshot/identity/evidence/dependency/discovery fingerprints |
| MI-16 | Dispositions/diagnostics | Entire candidates/scope/counts/global diagnostics, including conflicts outside filter, not merely historical eight BLOCK |
| MI-17 | Dependency/RAW coverage | Whole coverage/PBP field states/counts/diagnostics/safety; no query/cap/registry changes |
| MI-18 | No unauthorized behavior | Offline engine/network tripwires; preserved synthetic apply atomicity/lock/audit; disposable-only integration; live read-only protections and false/zero safety |

Controlled unit/disposable tests compare full in-memory load_inputs/plan bodies. Do not dump
operational RAW payload inventories in live profiling. Live acceptance compares COMPLETE
compact discovery reports and a bound semantic receipt of existing full-plan/snapshot hashes
observed at P.build_plan return. Missing historical snapshot/plan bytes cannot be reconstructed
or claimed directly compared; hashes are compared honestly. Full-body equivalence is separately
established in controlled differential tests. Any additional live semantic sidecar needs
review before execution. No new global hash or duplicate comparator is introduced.

## 11. Version-aware comparative benchmark provenance design

The original harness pins accepted source through profiling/artifacts.py:60-92,188-207 and
catalog.py:3-8,36-61; worker.py:41-58 checks bytes before workload imports. Do not monkeypatch
pins, edit old receipts, disable validators or add skip-provenance/accept-any-commit options.
Original profiling_run_v1_1 behavior/receipts remain preserved.

Propose a separate closed **remediation_memory_comparison_v1** diagnostic contract. Freeze
an independently reviewed original/candidate binding pair before any future live request.
Candidate/diagnostic commits do not yet exist: unresolved placeholders are NOT eligible live
inputs. A reviewed content manifest binds bytes/operator assertion, not authentication.

| Bound surface | Required manifest/receipt |
| --- | --- |
| Original production | Exact 575ce5e implementation; merge 5237d85 has identical production contents; exact chosen checkout HEAD/tree and workload inventory including synchronization service/identity omitted by original discovery-only catalog |
| Candidate production | Exact reviewed MEM-02 commit/tree, full workload inventory and explicit source.py-only production delta; reject other production/SQL/plan/hash/migration changes |
| Working bytes | Each arm's raw size/SHA256/population/import origins; additionally record Git blob/EOL identity, never substitute normalized content for raw execution bindings |
| Diagnostics | Exact reviewed comparative commit/inventories in both arms; same comparative mode/instrumentation for timing; legacy results are engineering references, not newly timed controls |
| Frozen inputs | Historical inventory, acceptance inventory/receipt, exact selections/filter from validated archive and local evidence identities; no re-fetch |
| Measurement | Explicit arm/ordinal/mode, code/delta/manifest hashes, fetch size, limits, environment/dependencies and settings-root lease identity without secrets |
| Custody | Parent initial, worker pre-import/initial/post-workload, parent final/preseal; arm-specific exact comparisons, not cross-arm provenance equality |
| Outputs | Versioned artifact inventory/seal, semantic/gate receipts, observations/worker identity/termination, complete input binding and permitted-delta identity |

Define the production inventory deterministically as every tracked Python file under
src/nfl_quant except diagnostics, plus the audited synchronization/discovery CLI entrypoints;
bind the complete sorted path population and each raw checksum for both arms. Diagnostic
inventory separately binds the legacy remediation_profiling package/CLI and the future
remediation_memory_comparison package/CLI, with explicit path populations for both; the old
package-level glob remains unchanged. Reject missing, extra or changed paths outside the exact delta.
This supersets the old 22-file discovery inventory without changing that old validator.

For same-instrumentation timing, an original-control benchmark checkout may need a distinct
diagnostic-only control commit: its production bytes must match the 575ce5e reference, while
its execution HEAD and added diagnostic bytes are recorded truthfully. Candidate benchmark
checkout likewise binds its reviewed production commit and exact diagnostic overlay/control
commit. Never label either instrumented checkout HEAD as 575ce5e unless it actually is;
freeze all source, diagnostic and execution-commit identities before live authorization.

Original production is checked against frozen accepted contents; candidate against its exact
reviewed delta and otherwise identical production. Additional diagnostics are separately
inventoried, not grounds to broaden production allowlists. Unknown commit/file/arm/mode/input
fails closed. Historical execution HEAD=575ce5e is never rewritten after merge.

### Minimal proposed diagnostic adaptations

MEM-F003 refinement: add future comparative modules under a separate
`src/nfl_quant/diagnostics/remediation_memory_comparison/` package and a dedicated benchmark CLI.
Do not add modules beside the legacy profiler: its package-level *.py glob binds population.
No comparative package is implemented in MEM-02A. They own new manifest/custody/receipt validation and reuse native lifecycle/resources
and semantic utilities, not another resolver. Original artifacts.py/catalog.py/completion.py/
worker.py validators remain unchanged. A narrowly versioned supervisor dispatch may select
only original or comparative hardcoded worker modules from an enum; no caller-supplied module,
callback or trust-bypass parameter. Its old default behavior must remain identical.

The SQL/result proxy must forward only the exact allowed query-local options and wrap
bounded fetches/close. The existing Q.Connection.execute accepts no execution-options keyword,
and its Result lacks close; this compatibility gap is explicit. Preferred A retains SQL
objects/text/binds, four logical initial queries and phase/ordinal classification even with
empty ESPN. R closure retains S16/caps. Do not turn initial queries into candidate-only scope.

Psycopg-generated DECLARE/FETCH/CLOSE may not appear individually in SQLAlchemy cursor events.
Do not broadly permit arbitrary cursor SQL or claim application query counts equal wire round
trips. Observe driver cursor kind/name-presence, fetch sizes/duration/rows, exhaustion/close,
and cancellation through the known result wrapper. Preserve READ ONLY/isolation/timeouts.

Versioned additive metrics: retrieval contract, logical query calls, fetch calls/requested/
returned rows, max observed fetch rows, total direct/reverse consumption, unique evidence
count, cursor observation, close status and existing plan/snapshot fingerprint receipt.
Buffered populations are observable only at container/fetch boundaries; exact driver bytes
remain NOT_MEASURED. Row counts are not byte counts. Current profiling synthetic.Rows.fetchmany
and remediation fixture Rows return repeated prefixes, so they must become progressive cursor
fakes before testing multi-fetch; a repeated slice is not exhaustion simulation.

Preserve S08/S09 meanings; distinguish open/execute, fetch and application evidence-processing
envelopes. Streaming moves work into FETCH: compare full acquisition/LOAD/DISCOVERY, not a
lower execute time alone. Preserve inclusive/exclusive accounting. S19 has 413 nested calls;
its inclusive sum is not elapsed PBP time. Leave PBP metrics/logic unchanged and version new
metrics rather than rewrite history.

Retain monitored startup/barrier, Windows Job Object containment, native/tree termination,
single-flight/manual recovery, sticky final resource reconciliation, preseal integrity,
output restrictions, no retry and no automatic progression. Comparative preflight/comparison
is offline with tripwires. Each separately authorized explicit single-arm invocation may
connect; no orchestration silently launches another arm, repetition or warmup.

## 12. Future MEM-04 performance acceptance proposal

Initial proposed objectives: >=30% reduction in both native working-set peak and sampled
private peak; exact semantics, zero business fingerprint changes/coverage loss/unauthorized
mutations; no material runtime regression. These are engineering targets, not production SLOs.

Full-precision historical targets are **5767.61171875 MiB native working set** and
**6123.43046875 MiB sampled private** (70% of 8239.4453125/8747.7578125). They approximate
5767.612/6123.430 MiB. A shifted S13 peak still counts; passing S09 alone is insufficient.
Sampled private peaks carry sampling uncertainty; native lifetime peak is stronger evidence
of transient working-set maxima. Guards are stopping controls, not acceptance thresholds.

### Controlled protocol - proposed, not executed

1. Freeze exact reviewed commits, inventories/delta, input scope, versions and thresholds
   before candidate measurements. Pass synthetic and disposable integration gates first.
2. Use fresh serial Windows processes, identical scope/mode/guards and comparable recorded
   host/database conditions, one settings-root lease and no concurrent profiler. Record
   measurement-time hardware facts when authorized/available; missing historical hardware
   cannot be reconstructed from today's host.
3. Three valid pairs/six explicit invocations, preregistered order **O,C / C,O / O,C**.
   Same reviewed minimal comparative instrumentation in both arms; detailed diagnostic runs
   are separate later requests. Each live execution requires separate authorization, with
   no automatic retry/replacement/warmup.
4. Keep wall 900s, process 12,288 MiB, available floor 8,192 MiB, sample 100ms and startup
   30s. Propose >=22,528 MiB available before scheduling (floor + full worker budget +2,048
   MiB background margin), subject to host review. This is headroom guidance, not a changed guard.
5. Record all outcomes, run/cache order, available-memory extrema, bindings and semantics.
   Do not flush OS/DB caches, restart DB or EXPLAIN automatically. Fresh workers do not make
   database/OS caches cold; alternating order mitigates, not isolates, cache/scheduling effects.
6. Each pair requires complete independent arm receipts, protection/resource/custody and
   exact semantic gates. Stop on incomplete/cancelled/conflicting/drifted evidence; preserve
   every outcome, never silently discard or replace runs. Separate read-only transactions
   do not prevent external writers; relevant source/report drift invalidates comparison.
7. For each memory metric require median(C_i/O_i)<=0.70 AND median(C)<=0.70*median(O), with
   every pair improving (<1.0). Also report historical absolute-target attainment. If paired
   and historical conclusions disagree, report conditional/inconclusive and review conditions,
   not acceptance from a favorable denominator. Report all raw values/ranges.
8. Provisional runtime rule: median DISCOVERY ratio<=1.10, no pair>1.15; median LOAD ratio
   also<=1.10, with no individual LOAD pair >1.15, so unchanged PBP cannot mask regression. Historical profile
   +10% is ~384.9800s, an illustration rather than current-control threshold.
9. If original DISCOVERY range exceeds 10% of its median, runtime is inconclusive. PBP
   uses preregistered symmetric divergence abs(C-O)/((C+O)/2): >10% between arm medians or
   >15% in any pair makes runtime attribution inconclusive; nonpositive durations invalidate
   comparison. Freeze this convention before live measurements. Three pairs cannot establish a robust
   confidence interval or isolated causal estimate. Additional runs/threshold revisions need
   explicit review/authorization, not automatic retry or post-hoc tuning. Memory-only success
   is insufficient for full acceptance if runtime/variance is inconclusive.

The initial 10% overall limit trades bounded runtime risk for large memory benefit, but
~69% PBP batch share makes overall wall alone insufficient. LOAD guardrail, same-mode paired
measurements and full distributions address masking. No PBP changes, timeout/cap increases,
new indexes or driver upgrades are permitted remedies within MEM-02.

## 13. Traceable future regression/integration matrix

All rows are REQUIRED FUTURE COVERAGE, not new tests executed or implemented in MEM-01.
Use unmodified original source in an independently bound process/worktree as differential
oracle, not a rewritten reference algorithm. Retain existing ambiguity/apply/RAW/report and
profiling safety tests.

| Group | Required cases / evidence | Invariants and proposed test location |
| --- | --- | --- |
| T01 empty | Empty direct, empty GSIS/ESPN sets, null IDs and non-null empty strings; same four queries/textual binds, no candidate narrowing | MI-03..06,10; test_depth_materialization.py, retained test_depth_bind_typing.py |
| T02 eras/keys | Weekly-only, snapshot-only, mixed, same numeric ID in different eras, sparse IDs; lexical-era/PK final order | MI-03,04,07,12; test_depth_materialization.py |
| T03 batching | Zero, B-1, B, B+1, 2B, 2B+1; exact/partial final batch, terminal exhaustion, multiple batches, requested/returned<=B and no all/fetchall; full membership | MI-01,03,04,12; test_depth_retrieval.py |
| T04 reverse | Reverse-only, ESPN-only, GSIS absent from statistics; all direct ESPN seeds and unchanged OR, no recursive initial expansion | MI-03..06,13,16; test_preflight.py/test_depth_materialization.py |
| T05 repeats | Direct last-wins/no new rejection, all direct IDs seed ESPN; identical reverse accepted AND replaced; inconsistent reverse repeated physical representations rejected in accepted order | MI-07,08,12; test_depth_materialization.py |
| T06 equality | RAW-only, run metadata, projected columns, hashes and all clocks; null/missing, dict ordering/list ordering, numeric/bool/signed-zero/equal aware instants; equal mappings/different canonical hashes and representative-dependent final validation | MI-08,09; test_depth_materialization.py |
| T07 invalid RAW/run | Hash/projection mismatch, invalid source/run provenance/partition, missing fields, invalid/naive clocks, legacy/snapshot; two simultaneous faults preserve sorted validation precedence | MI-09..11,16; test_preflight.py/test_depth_materialization.py |
| T08 pinned statistics | Full memberships/records_extracted, reused run partitions, missing slices, duplicate grain, clocks, exact appearances and existing statistics signed-zero compatibility | MI-01,02,09..11; retained test_preflight.py/test_signed_zero.py |
| T09 identity | Multiple ESPN per GSIS, multiple GSIS per ESPN, canonical target/owner conflicts, stale mappings, global/out-of-filter diagnostics | MI-13,16; test_preflight.py/test_apply.py/remediation test_discovery.py |
| T10 lifecycle | Normal close, partial fetch failure, RAW validation failure after cursor closure, cancellation, execute/fetch/close failure; no partial authority/unbounded fallback/automatic retry | MI-08,09,18; test_depth_retrieval.py/versioned proxy tests |
| T11 context | Query-local options only on initial depth; no persistent leakage to games/teams/closure/PBP; same RR/READ ONLY and apply RC/locks/own writes, no extra transaction | MI-03,04,10,17,18; test_depth_retrieval.py/test_apply.py |
| T12 full semantics | Complete load_inputs, unfiltered and filtered plans except only created_at; relevant identity inventory/global diagnostics/scope/counts/snapshot/crosswalk and existing hashes | MI-01..16; test_depth_semantic_equivalence.py, complete fixtures rather than counts alone |
| T13 discovery/coverage | Complete validated report except created_at; dependencies, RAW/PBP field states/counts/diagnostics, physical conflicts, safety and all candidate outcomes | MI-14..18; remediation test_discovery.py/test_integrated_coverage.py/test_physical_evidence.py/test_pbp_references.py |
| T14 diagnostic API | Exact SQL/options allowlisting, rows counted once, progressive cursor fakes, fetch/close/cancel metrics, empty-ESPN phase attribution, engine/network tripwires | MI-03,04,12,18; profiling test_memory_comparison.py/test_synthetic.py/test_live_contracts_offline.py |
| T15 provenance | Wrong commit/population/origin/delta/archive/arm/mode rejected; changed bytes before import/preseal rejected; original validator still rejects changed production; old receipts untouched | MI-14,15,18; test_memory_comparison.py/test_completion_custody.py |
| T16 containment | Barrier never released on failed custody/monitoring; lease contention, Job Object, native/tree termination, sticky peaks/final counters/finalization/no retries | MI-18; retained test_supervisor.py/test_windows_lifecycle.py/test_completion_custody.py |

### Future disposable PostgreSQL strategy

Use only an explicitly disposable isolated test instance, test-only target/credentials and
fail-closed target allowlisting; refuse ordinary developer/shared/production/unknown URLs.
No database/container/schema/credential is created or contacted in MEM-01.

Seed actual depth schema with synthetic large JSONB, both eras, sparse/cross-era IDs,
reverse-only links and exact fetch boundaries. Use installed supported versions and compare
complete original/candidate outputs in stable snapshots. Inspect actual psycopg named
ServerCursor/non-withhold state, DBAPI fetch requests, bounded returned counts and cleanup.
Verify RR/READ ONLY, unchanged SET LOCAL timeouts and no option leakage to later queries.
Exercise open/fetch/cancel/timeout/partial-consumption failures and rollback; confirm no
remaining server portal afterward, not just a local closed flag.

Separately test READ COMMITTED pre/post synthetic writes, existing PlayerStore lock order,
read-own-writes and rollback/audit atomicity. A second DISPOSABLE connection can introduce
controlled source changes to compare cursor snapshot and accepted fail-closed behavior.
Prove actual parameter expansion for empty lists and unsupported pipeline/autocommit failure
handling. Mocks returning slices cannot prove driver buffering. Applying existing migrations
to that disposable test target needs its later authorization; no operational migration or
migration-file change is proposed. No EXPLAIN or operational database test in MEM-01.

## 14. Exact proposed future file-change inventory

These are PROPOSALS, not modifications in this checkpoint. Keep production scope to one
file, with no application CLI, SQL text/bind, plan, model, schema or feature change.

| Phase/surface | Proposed files | Boundary |
| --- | --- | --- |
| MEM-02 production | Modify src/nfl_quant/core/players/synchronization/source.py only | Local lifecycle/full-evidence helpers, fixed batch size, query-local streaming and incremental seeds; retain DEPTH_SQL objects, exact validation and output |
| Shared fixtures | Modify tests/core/players/synchronization/conftest.py and tests/core/players/remediation/conftest.py | Progressive fetch/close/options state while preserving inherited/dynamically loaded fixtures |
| Focused source tests | Add tests/core/players/synchronization/test_depth_retrieval.py, test_depth_materialization.py, test_depth_semantic_equivalence.py; retain/extend test_depth_bind_typing.py, test_preflight.py, test_apply.py only for real gaps | T01-T12, full equality/failure/apply coverage |
| Comparative definitions | Add src/nfl_quant/diagnostics/remediation_memory_comparison/__init__.py, contracts.py, comparison.py, worker.py | New closed per-arm provenance/custody/receipt contract; old artifacts.py/catalog.py/completion.py/worker.py validation unchanged |
| Diagnostic compatibility | Modify src/nfl_quant/diagnostics/remediation_profiling/sql.py, supervisor.py, synthetic.py, metrics.py through explicit versioned paths | Bounded option/fetch/close proxy, hardcoded worker dispatch, progressive fakes and additive fields; old default behavior/safety preserved |
| Diagnostic CLI/tests | Add scripts/diagnostics/benchmark_player_identity_remediation_memory.py, tests/diagnostics/remediation_profiling/test_memory_comparison.py; extend test_synthetic.py, test_live_contracts_offline.py, test_completion_custody.py, test_supervisor.py | Explicit single-arm invocation/offline comparison, no hidden runs/retries; retain old receipt/driver/containment checks |
| Disposable integration | Add tests/integration/test_player_identity_depth_retrieval_postgresql.py with explicit safe-target gating | Driver buffering, transaction/timeout/cleanup and full semantic proof; infrastructure reviewed separately |
| Documentation | Update this document with reviewed frozen commits/inventories and later results | No placeholder can authorize live runs |

If adapters require wider production changes or weakened old provenance, stop and amend the
design for independent review before implementation. No service/plan/repository/adapter/hash,
index/migration/settings, PBP or generic framework redesign is implicitly permitted. Test
fakes should expose minimal cursor mechanics, not duplicate loader algorithms.

## 15. Sequence, definition of done and unresolved risks

| Checkpoint | Sequence and definition of done |
| --- | --- |
| MEM-01 | Merge/custody verification, caller/lifetime/API audit, contract/alternative/invariant/benchmark/test design. One uncommitted/unpushed document, no runtime/test changes; independent review next |
| MEM-02 | After approval: freeze scope; implement A+C; add differential/fault tests and fixture support; implement closed comparative provenance/adapters; run scoped/full regressions/lint/format plus separately authorized disposable integration; review exact delta/commits. Done only with genuine driver boundedness and complete integrity/semantic equivalence proved; performance acceptance remains MEM-04 |
| MEM-03 conditional | Review MEM-02 measurements; only if justified, separately prove comparison/last-representative/failure-order equivalence before compact retention. New implementation approval; no digest shortcut |
| MEM-04 | Freeze exact reviewed source/diagnostic/delta bindings, separately authorize controlled read-only runs, enforce preregistered semantic/memory/runtime rules, preserve every outcome and publish for review. No apply/promotion/automatic next phase |

Remaining uncertainties before future live acceptance:

- Actual named-cursor buffering, RC snapshot behavior, timeout exposure, pipeline behavior
  and failure cleanup are not PostgreSQL-verified. Source/API inspection is not integration.
- Full evidence and planner normalization remain O(U); S13 may become the peak. Large rows
  have unbounded bytes even with bounded row counts; 30% improvement is a target, not promise.
- Global engine settings are intentionally unchanged. Unknown real drivers/cursor factories
  cannot be treated like mocks or silently fall back to unbounded client buffering.
- Query work shifts to FETCH. Lower execute time alone is misleading; server sort/memory,
  environment and cache effects remain unmeasured. No implicit query/index/PBP optimization.
- Python equality differs from canonical hashes; early validation/first-wins changes failures.
- Candidate/diagnostic commits and exact inventories do not yet exist; live manifest gates
  remain unresolved until review, never filled by trusting arbitrary caller commit strings.
- Three pairs have limited variability evidence; failed/drifted runs cannot be excluded.
  More runs or thresholds require review, not automatic tuning.
- The loader is shared with apply. Preserve locks, stale-plan/post-write validation and
  rollback/atomicity even though this design checkpoint performs no write-path execution.

## 16. MEM-01 QA and preservation

Newly executed: offline repository/source/API/design inspection, tree/provenance verification,
artifact validation under tripwires, numeric-equality/hash design probes, documentation/scope/
whitespace and custody checks. No new pytest/Ruff suite, synthetic profiling worker, EXPLAIN,
live discovery or PostgreSQL connection was executed. No package install/upgrade/config change.

Historical regression baseline ONLY: profiling 126 passed, remediation 711, synchronization
104, ingestion 189, full pytest 4,124 with the known joblib Windows physical-core detection
warning. These are not newly executed tests or evidence for an unimplemented candidate.

Before/after custody covers original HEAD/branch/status/index bytes/staged empty blob,
extensionless draft docs/NFLQuant_PP03_CP3_3b_5_Canonical_Identity_Remediation_Contract_V1:
46,417 bytes, SHA256 8bf7283ee65a9a85273da3c1997ef19194fc0d35cd96d7749234c02ec52703d2;
stash 6d82d16fe9b3108c644db54f8a372975dc8f81a6. Original checkout stays on
feat/player-identity-remediation-evidence-v1 at 244786efdf19204c784414900fb9a9ae92e8c252.
Approval/coverage/planner/profiling HEADs, branches, clean status and index bytes remain
preserved. The 206 existing files inventoried before work include historical/frozen archives,
PROF-01/01.1 QA and original PROF-02B/03 artifacts, including private IPC; bytes unchanged.
Nothing is regenerated or written over accepted evidence. New worktree HEAD stays at the
merge, index unstaged, with only this new document. Fetch/worktree creation changed authorized
Git metadata, not original tracked/index/draft bytes. No runtime, SQL, tests or migrations changed.

## 17. Exact source-audit and repository-wide search inventory

The following 78 repository files were inspected for source, definitions, callers, contracts,
fixtures or relevant tests. Test inspection is not test execution. Installed packages are
separately listed in section 7. Caller searches cover every tracked text file, including
paths outside this focused inventory. Baseline line counts aid exact source identification.

| Audited repository path | Baseline lines |
| --- | ---: |
| `src/nfl_quant/core/players/synchronization/source.py` | 270 |
| `src/nfl_quant/core/players/synchronization/plan.py` | 368 |
| `src/nfl_quant/core/players/synchronization/service.py` | 212 |
| `src/nfl_quant/core/players/synchronization/__init__.py` | 5 |
| `scripts/core/sync_player_identities.py` | 129 |
| `scripts/core/discover_player_identity_remediation.py` | 86 |
| `scripts/core/plan_player_identity_remediation.py` | 41 |
| `src/nfl_quant/core/players/remediation/discovery.py` | 265 |
| `src/nfl_quant/core/players/remediation/repository.py` | 87 |
| `src/nfl_quant/core/players/remediation/crosswalk.py` | 99 |
| `src/nfl_quant/core/players/remediation/contracts.py` | 184 |
| `src/nfl_quant/core/players/remediation/discovery_validation.py` | 461 |
| `src/nfl_quant/ingestion/nflverse/depth_chart_contract.py` | 96 |
| `src/nfl_quant/ingestion/hashing.py` | 62 |
| `src/nfl_quant/db/engine.py` | 18 |
| `src/nfl_quant/core/players/identity.py` | 55 |
| `src/nfl_quant/ingestion/nflverse/depth_charts.py` | 111 |
| `migrations/versions/0002_create_meta_tables.py` | 258 |
| `migrations/versions/0012_create_qb_starter_context.py` | 229 |
| `src/nfl_quant/diagnostics/remediation_profiling/__init__.py` | 1 |
| `src/nfl_quant/diagnostics/remediation_profiling/artifacts.py` | 264 |
| `src/nfl_quant/diagnostics/remediation_profiling/catalog.py` | 65 |
| `src/nfl_quant/diagnostics/remediation_profiling/cli.py` | 417 |
| `src/nfl_quant/diagnostics/remediation_profiling/completion.py` | 247 |
| `src/nfl_quant/diagnostics/remediation_profiling/instrumentation.py` | 126 |
| `src/nfl_quant/diagnostics/remediation_profiling/lifecycle.py` | 285 |
| `src/nfl_quant/diagnostics/remediation_profiling/metrics.py` | 170 |
| `src/nfl_quant/diagnostics/remediation_profiling/resources.py` | 159 |
| `src/nfl_quant/diagnostics/remediation_profiling/safety.py` | 33 |
| `src/nfl_quant/diagnostics/remediation_profiling/sql.py` | 356 |
| `src/nfl_quant/diagnostics/remediation_profiling/supervisor.py` | 252 |
| `src/nfl_quant/diagnostics/remediation_profiling/synthetic.py` | 278 |
| `src/nfl_quant/diagnostics/remediation_profiling/worker.py` | 168 |
| `tests/core/players/remediation/__init__.py` | 1 |
| `tests/core/players/remediation/approval_fixtures.py` | 155 |
| `tests/core/players/remediation/conftest.py` | 209 |
| `tests/core/players/remediation/coverage_fixtures.py` | 92 |
| `tests/core/players/remediation/planner_fixtures.py` | 154 |
| `tests/core/players/remediation/test_appearance_grain.py` | 76 |
| `tests/core/players/remediation/test_approval.py` | 166 |
| `tests/core/players/remediation/test_approval_adversarial.py` | 261 |
| `tests/core/players/remediation/test_approval_io.py` | 274 |
| `tests/core/players/remediation/test_batch_preservation.py` | 161 |
| `tests/core/players/remediation/test_classification.py` | 194 |
| `tests/core/players/remediation/test_cli.py` | 96 |
| `tests/core/players/remediation/test_contracts.py` | 74 |
| `tests/core/players/remediation/test_crosswalk.py` | 51 |
| `tests/core/players/remediation/test_dependencies.py` | 91 |
| `tests/core/players/remediation/test_discovery.py` | 192 |
| `tests/core/players/remediation/test_discovery_validation.py` | 260 |
| `tests/core/players/remediation/test_evidence.py` | 115 |
| `tests/core/players/remediation/test_evidence_coverage.py` | 240 |
| `tests/core/players/remediation/test_evidence_semantics.py` | 382 |
| `tests/core/players/remediation/test_integrated_coverage.py` | 189 |
| `tests/core/players/remediation/test_pbp_references.py` | 200 |
| `tests/core/players/remediation/test_physical_evidence.py` | 207 |
| `tests/core/players/remediation/test_plan_pbp_validation.py` | 64 |
| `tests/core/players/remediation/test_plan_validation.py` | 138 |
| `tests/core/players/remediation/test_planner.py` | 287 |
| `tests/core/players/remediation/test_planner_io.py` | 151 |
| `tests/core/players/remediation/test_reachability.py` | 161 |
| `tests/core/players/remediation/test_repository.py` | 32 |
| `tests/core/players/synchronization/__init__.py` | 1 |
| `tests/core/players/synchronization/conftest.py` | 298 |
| `tests/core/players/synchronization/test_apply.py` | 200 |
| `tests/core/players/synchronization/test_cli.py` | 172 |
| `tests/core/players/synchronization/test_depth_bind_typing.py` | 52 |
| `tests/core/players/synchronization/test_preflight.py` | 291 |
| `tests/core/players/synchronization/test_signed_zero.py` | 94 |
| `tests/diagnostics/remediation_profiling/conftest.py` | 36 |
| `tests/diagnostics/remediation_profiling/helper_lifecycle.py` | 72 |
| `tests/diagnostics/remediation_profiling/test_artifacts_cli.py` | 153 |
| `tests/diagnostics/remediation_profiling/test_completion_custody.py` | 674 |
| `tests/diagnostics/remediation_profiling/test_live_contracts_offline.py` | 73 |
| `tests/diagnostics/remediation_profiling/test_metrics.py` | 131 |
| `tests/diagnostics/remediation_profiling/test_supervisor.py` | 318 |
| `tests/diagnostics/remediation_profiling/test_synthetic.py` | 142 |
| `tests/diagnostics/remediation_profiling/test_windows_lifecycle.py` | 216 |

### All baseline symbol-search matches

Literal text matches below include documentation and homonyms; use section 3 for actual
function/import identities. All one-based line references precede this document.

#### `load_inputs`

| Baseline tracked path | Matching lines |
| --- | --- |
| `docs/player_identity_remediation_discovery_v1.md` | 28 |
| `docs/player_identity_remediation_resource_profiling_v1.md` | 45, 220 |
| `docs/player_identity_remediation_resource_profiling_v1_results.md` | 202 |
| `scripts/features/validate_team_game_qb_context.py` | 13, 37 |
| `src/nfl_quant/core/players/remediation/discovery.py` | 8, 62 |
| `src/nfl_quant/core/players/synchronization/service.py` | 9, 29, 38 |
| `src/nfl_quant/core/players/synchronization/source.py` | 124 |
| `src/nfl_quant/diagnostics/remediation_profiling/instrumentation.py` | 52 |
| `src/nfl_quant/features/team_game_availability/publisher.py` | 9, 30 |
| `src/nfl_quant/features/team_game_availability/repository.py` | 9 |
| `src/nfl_quant/features/team_game_availability/validation.py` | 21, 310 |
| `src/nfl_quant/features/team_game_qb_context/publisher.py` | 9, 27 |
| `src/nfl_quant/features/team_game_qb_context/repository.py` | 23 |
| `tests/core/players/synchronization/test_preflight.py` | 44, 52 |
| `tests/diagnostics/remediation_profiling/test_synthetic.py` | 31, 51 |
| `tests/features/availability/test_persistence.py` | 144, 160, 170 |
| `tests/features/team_game_qb_context/test_qb_cli.py` | 38, 87 |
| `tests/features/team_game_qb_context/test_qb_integration_regressions.py` | 97 |
| `tests/features/team_game_qb_context/test_qb_validation_repository.py` | 150 |

#### `DEPTH_SQL`

| Baseline tracked path | Matching lines |
| --- | --- |
| `docs/player_identity_remediation_resource_profiling_v1.md` | 223 |
| `src/nfl_quant/core/players/remediation/repository.py` | 5, 50 |
| `src/nfl_quant/core/players/synchronization/source.py` | 59, 197, 205 |
| `src/nfl_quant/diagnostics/remediation_profiling/sql.py` | 60 |
| `src/nfl_quant/diagnostics/remediation_profiling/synthetic.py` | 199 |
| `tests/core/players/synchronization/conftest.py` | 188, 189 |
| `tests/core/players/synchronization/test_depth_bind_typing.py` | 7, 12, 39, 42 |

#### `depth_sql`

| Baseline tracked path | Matching lines |
| --- | --- |
| `src/nfl_quant/core/players/synchronization/source.py` | 41, 59 |

#### `adapt_depth_chart`

| Baseline tracked path | Matching lines |
| --- | --- |
| `docs/player_identity_remediation_resource_profiling_v1.md` | 223 |
| `src/nfl_quant/core/players/remediation/repository.py` | 6, 62 |
| `src/nfl_quant/core/players/synchronization/source.py` | 7, 223 |
| `src/nfl_quant/diagnostics/remediation_profiling/instrumentation.py` | 67, 68 |
| `src/nfl_quant/ingestion/nflverse/depth_chart_contract.py` | 63 |
| `src/nfl_quant/ingestion/nflverse/depth_charts.py` | 15, 81 |
| `tests/core/players/synchronization/conftest.py` | 12, 46 |
| `tests/core/players/synchronization/test_preflight.py` | 137, 144, 176, 183 |
| `tests/features/team_game_qb_context/test_identity_ingestion.py` | 15, 84, 91, 118, 119, 129, 139, 150, 156, 158 |
| `tests/features/team_game_qb_context/test_qb_integration_regressions.py` | 13, 33, 54, 80 |

#### `build_plan`

| Baseline tracked path | Matching lines |
| --- | --- |
| `docs/player_identity_remediation_discovery_v1.md` | 28 |
| `docs/player_identity_remediation_planner_v1.md` | 33 |
| `docs/player_identity_remediation_resource_profiling_v1.md` | 45, 225 |
| `scripts/core/plan_player_identity_remediation.py` | 12, 24 |
| `src/nfl_quant/core/players/remediation/discovery.py` | 7, 63 |
| `src/nfl_quant/core/players/remediation/planner.py` | 252 |
| `src/nfl_quant/core/players/synchronization/plan.py` | 29 |
| `src/nfl_quant/core/players/synchronization/service.py` | 8, 30, 38 |
| `src/nfl_quant/diagnostics/remediation_profiling/catalog.py` | 25 |
| `src/nfl_quant/diagnostics/remediation_profiling/instrumentation.py` | 65 |
| `tests/core/players/remediation/approval_fixtures.py` | 8, 49, 88 |
| `tests/core/players/remediation/test_appearance_grain.py` | 11, 35, 43, 63 |
| `tests/core/players/remediation/test_batch_preservation.py` | 12, 30, 76, 104, 151, 155 |
| `tests/core/players/remediation/test_discovery_validation.py` | 9, 188, 202, 215 |
| `tests/core/players/remediation/test_physical_evidence.py` | 16, 103, 113, 140, 162, 205 |
| `tests/core/players/remediation/test_plan_validation.py` | 10, 58, 69, 96, 124, 133 |
| `tests/core/players/remediation/test_planner.py` | 9, 27, 57, 82, 93, 117, 128, 130, 142, 145, 181, 190, 202, 216, 234, 244, 285 |
| `tests/core/players/remediation/test_planner_io.py` | 16, 99 |

## 18. Review status

```text
MEM-01 SOURCE MATERIALIZATION AUDIT — COMPLETE
CURRENT SEMANTIC CONTRACT — DOCUMENTED
MEM-02 APPROACH — PROPOSED
MEM-03 — CONDITIONAL
COMPARATIVE BENCHMARK DESIGN — COMPLETE
SEMANTIC INVARIANTS — DOCUMENTED
REGRESSION & INTEGRATION TEST DESIGN — COMPLETE
HISTORICAL EVIDENCE CUSTODY — VERIFIED
PRODUCTION IMPLEMENTATION CHANGES — ZERO
POSTGRESQL CONNECTIONS — ZERO
LIVE PROFILING — NOT EXECUTED
CRD-F012 — OPEN
CRD-F013 — OPEN
MEM-01 DESIGN — READY FOR INDEPENDENT REVIEW
OPERATIONAL APPLY — NOT AUTHORIZED
```

## 19. Independent review refinements - recorded before MEM-02A implementation

The independently reviewed original document's raw SHA256 is
`2462d00102cc60caa5a79d77d426c0f7711ee096770d1700eda1b353617cd310` (71,361 bytes).
The local original matches exactly, including LF endings; no EOL/content difference needed
resolution. The CRLF rendering would have SHA256
`3959ce61ad4078534b064f436921609d174a3984509392c933d1ed347a703b96`.
This section intentionally refines the reviewed design; it does not overwrite evidence.

| Finding | Accepted refinement / implementation boundary |
| --- | --- |
| MEM-F001 | Before the first initial depth execution require PostgreSQL dialect, psycopg driver and advertised server-side cursor support. Request only query-local stream_results=True/max_row_buffer=2000. Observe the public result.cursor as an open named psycopg.ServerCursor without WITH HOLD before mapping consumption. Unsupported/unverifiable capability fails closed, with no fallback. Fetch exactly bounded mappings, reject >2000 rows, release each consumed batch container. Actual driver buffering remains unproved offline. |
| MEM-F002 | Explicitly own results, including mapping setup/consumer/cancellation failures. Installed SQLAlchemy CursorResult.close -> _soft_close -> Connection._safe_close_cursor logs/suppresses ordinary cursor-close exceptions. Use captured cursor's PUBLIC close/closed APIs to observe explicit closure failures, then release result state. Detect auto-exhaustion that detached a still-open cursor. Cleanup errors abort success; when a primary BaseException exists, keep that exception and attach fixed cleanup-failure notes. This proves local attempts/state only, never remote portal cleanup after failed transactions. |
| MEM-F003 | Legacy artifacts.provenance and verify_implementation_bytes enumerate remediation_profiling/*.py. Future comparative code goes in separate remediation_memory_comparison package with its own explicit inventory; no module addition/provenance weakening in the legacy package. Defer implementation to MEM-02B and preserve original worktree/receipts. |
| MEM-F004 | Future minimal AND detailed comparative modes observe already computed snapshot_fingerprint and plan_fingerprint at the existing build_plan return in BOTH arms. Record scalar fingerprints only: no new full-plan hashing, RAW serialization or retained plan copies. Keep comparable LOAD/DISCOVERY boundaries. Defer to MEM-02B. |
| MEM-F005 | Discovery AND LOAD: median C/O <=1.10, no individual pair C/O >1.15. PBP materiality uses symmetric divergence abs(C-O)/((C+O)/2): >10% between arm medians or >15% within any pair makes runtime attribution inconclusive; nonpositive durations invalidate comparison. Freeze methodology before measurements, never alter after observing candidate results. MEM-03 requires a separate decision after initial MEM-02 comparative review. |

Supported capability is the inspected public SQLAlchemy 2.0.54 / psycopg 3.3.6 API path,
not a claim that other real drivers or unobservable proxy results are safe. No private driver
API, raw-driver SQL, global engine option, isolation, transaction or lock change is permitted.
Result creation errors remain owned by SQLAlchemy/caller transaction cleanup; once a result
is returned our helper closes it on every path. Underlying automatic close may already have
occurred during terminal fetch: a captured cursor left open after result detachment is failure,
not a success repaired silently. Explicit public close is cleanup, not a query retry.

MEM-02A only implements source.py and offline tests/fixtures. The unmodified legacy SQL
proxy lacks execute execution_options forwarding and Result.close/cursor observation; its
candidate compatibility is explicitly pending MEM-02B. It must not be patched to bypass
provenance or guards. Genuine original-bound harness tests can run against accepted source;
no full candidate profiling/regression acceptance is claimed. MEM-02C owns actual driver/
portal/transaction integration; MEM-04 owns live performance acceptance.

## 20. MEM-02A implemented boundary and offline verification

HEAD remains 5237d85045a4138764ed06fc67b3eaa6aa67ca26 on the existing memory-optimization
branch/worktree. Only source.py changes in production. No diagnostic runtime module/package,
service, planner, SQL text/bind, adapter/hash, closure query, PBP, ingestion, configuration or
migration changes. No commit/push/PR/live connection or later checkpoint was performed.
Sections 1-18 retain the reviewed MEM-01 audit/proposals and historical QA; sections 19-20
record current refinements/implementation. Old baseline line references remain historical.

### Production change and public capability contract

The exact production diff adds contextmanager/psycopg.ServerCursor imports, fixed internal
_DEPTH_BATCH_SIZE=2000 and four local helpers: _depth_result, _close_depth_result,
_retain_depth_rows and _load_depth_crosswalk. load_inputs replaces only initial depth
materialization/projection with the helper call; its statistics/canonical/game/team/return
logic stays unchanged. Original depth_sql and DEPTH_SQL constructors, String expanding
binds and all other pre-existing functions/constants remain AST-identical. The final
run/RAW validation and seven-field projection move intact into the depth helper.

Pre-query dialect/driver/server-cursor capability is fail-closed. A returned public cursor
must be an open named psycopg.ServerCursor with withhold=False before mappings are consumed.
Request query-local stream_results/max_row_buffer, repeatedly fetch mappings of 2000,
reject >2000 and explicitly delete consumed batch containers. The four phase/era statements,
parameters, complete direct ESPN seeds, exact full-row reverse comparison and unconditional
last replacement remain unchanged. Full retained evidence is O(U), not constant memory.
All results must finish/close before sorted RAW validation. Helper return releases evidence.

Cleanup uses public cursor.close/closed and result.close/closed. It owns mapping-setup,
partial-fetch, wrong-cursor, over-bound, duplicate, consumer/cancellation and normal paths.
A detached result with a still-open captured cursor after automatic exhaustion is failure.
Explicit close errors fail success even if SQLAlchemy suppresses a later automatic attempt.
If a primary BaseException exists it is re-raised unchanged, with fixed exception-type-only
cleanup-failure notes. Result-creation errors remain SQLAlchemy/caller transaction ownership.
No retry/fallback, new transaction/isolation/lock or arbitrary driver SQL/private driver API.
Public local closure observations do NOT verify remote portal cleanup after DB errors.

### Exact differential oracle and fixture scope

The session fixture reads exactly
5237d85045a4138764ed06fc67b3eaa6aa67ca26:src/nfl_quant/core/players/synchronization/source.py
through local Git, verifies SHA256
b143b823d8d9455c83c2e984ec6e8d21fa66db330c92ac578feaf9ff44fce9d9, and compiles unchanged
bytes into a separate module namespace, never installed in canonical sys.modules. Independent
fixture states use that module's original statement identities versus candidate identities.
There is no rewritten oracle algorithm. Discovery alias/module-state changes are confined
to monkeypatch.context()/finally and restored. Full inputs, crosswalk fields/order,
unfiltered/filtered plans, snapshots/plan hashes, diagnostics/identity/candidates and entire
validated discovery coverage/safety/fingerprints compare; only root creation clocks are removed.

Shared test fixtures now model progressive fetch/exhaustion, options, cursor observation,
closure and injected failures. Remediation CoverageEngine additionally forwards the new
keyword; no resolver logic is added to fixtures. Initial combined regression exposed this
missing forwarding (485 failed/330 passed); after fixing it all final gates below pass.
No failed tests were skipped/suppressed or redefined to claim success.

### Newly executed QA commands and actual results

All pytest commands ran through a temporary ignored QA launcher which inserts this worktree's
src and blocks real SQLAlchemy engine construction/connect, psycopg connection entrypoints
and socket connect/connect_ex/create_connection for the whole pytest invocation. Synthetic
PlayerStore on fake connections remains allowed so apply/lock/rollback tests can execute.
The launcher is local QA scratch, not a tracked script/diagnostic implementation. Collected
paths were inspected/classified as offline. No unclassified full suite was run.

Working directory is the memory-optimization worktree. Exact interpreter:
D:/PycharmProjects/NFLQuant/.venv/Scripts/python.exe. In commands below $Python denotes that
path; Offline is tmp/run_mem02a_offline_pytest.py (protected launcher).

| Final command | Actual result |
| --- | --- |
| $Python $Offline -q tests/core/players/synchronization/test_depth_retrieval.py tests/core/players/synchronization/test_depth_materialization.py tests/core/players/synchronization/test_depth_semantic_equivalence.py --tb=short | 77 passed, 1.05s |
| $Python $Offline -q tests/core/players/synchronization --tb=short | 181 passed, 1.49s (includes 77 new focused cases) |
| $Python $Offline -q tests/core/players/remediation --tb=short | 711 passed, 24.56s |
| $Python $Offline -q tests/ingestion/nflverse --tb=short | 189 passed, 0.71s |
| $Python -m ruff check src/nfl_quant/core/players/synchronization/source.py tests/core/players/synchronization tests/core/players/remediation | All checks passed |
| $Python -m ruff format --check src/nfl_quant/core/players/synchronization/source.py tests/core/players/synchronization tests/core/players/remediation | 40 files already formatted |

The historical legacy profiler 126-pass gate remains bound to its preserved original
implementation/worktree; it was NOT rerun against the candidate and is not a new acceptance
claim. Its exact source/validators/diagnostic inventory/test files remain unchanged. The
new focused test explicitly demonstrates the old SQL proxy's execution_options incompatibility
with no execution/fallback. Candidate harness compatibility is pending, not green or skipped.
The original-bound profiling test path remains
D:\PycharmProjects\NFLQuant\tmp\pp03-resource-profiling-v1\tests\diagnostics\remediation_profiling.

### Required MEM-02B / MEM-02C work and limitations

MEM-02B must implement separate comparative package/inventory and exact arm bindings;
versioned SQL proxy keyword forwarding, public cursor observation, bounded progressive
fetch/close/cancellation metrics and failure ownership; compatible synthetic fakes; existing
snapshot/plan fingerprint observation even in minimal mode; LOAD/DISCOVERY timing parity;
unchanged legacy provenance/allowlisting/receipts/default behavior. Do not merely bypass
old source checks or adapt the current proxy to accept arbitrary execution options.

MEM-02C must prove actual server cursor buffering, bind behavior, READ COMMITTED/RR and
read-only semantics, timeout boundaries and remote portal cleanup in disposable PostgreSQL
under later authorization. Mock ServerCursor observations prove only offline contract logic.
Native memory improvement, runtime acceptance and variability are unmeasured. MEM-03 is a
separate decision AFTER initial comparative results; no early projection or PBP optimization.

Frozen acceptance 33 files/derived receipt and historical nine targets were verified under
accepted no_database/network tripwires before implementation; before/after custody covers
206 artifact files and original checkout/index/draft/stash/existing worktrees. No originals
were rewritten. Git scope/whitespace and preservation checks are part of final delivery.

```text
MEM-01 DESIGN REFINEMENTS — COMPLETE
MEM-02A BOUNDED RETRIEVAL — IMPLEMENTED
INCREMENTAL FULL-ROW RETENTION — IMPLEMENTED
EXISTING DUPLICATE SEMANTICS — PRESERVED
OFFLINE DIFFERENTIAL EQUIVALENCE — VERIFIED
OFFLINE REGRESSION GATES — 77 focused / 181 synchronization / 711 remediation / 189 ingestion passed
REAL DRIVER BUFFERING — NOT YET VERIFIED
POSTGRESQL CURSOR INTEGRATION — PENDING
COMPARATIVE HARNESS — PENDING MEM-02B
LIVE PERFORMANCE ACCEPTANCE — PENDING
HISTORICAL EVIDENCE — PRESERVED
POSTGRESQL CONNECTIONS — ZERO
OPERATIONAL DATABASE MUTATIONS — ZERO
CRD-F012 — OPEN
CRD-F013 — OPEN
OPERATIONAL APPLY — NOT AUTHORIZED
```

## 21. MEM-02B comparative harness

The accepted MEM-02A production source remains byte-identical at
`d72ce0def02c61e04163af96afbf7d6ebf6ce3ff39bcf9d7b5d375b139283c28`.
The reviewed production patch and independent review package also match their pinned hashes.
No production or legacy profiler module is modified by MEM-02B.

The separate [comparative contract](player_identity_remediation_memory_comparison_v1.md)
records the implemented package/CLI, closed per-arm Git/raw-byte/checkout inventory model,
exact SQL/result proxies, existing scalar fingerprint observer, shared monitored startup/
containment/lease primitives, independently recomputed receipts, deterministic preregistered
comparison and exact later freeze/checkout procedure. Current uncommitted synthetic bindings
cannot authorize live mode. No historical HEAD, receipt or archive is rewritten.

Actual driver/portal/transaction integration remains MEM-02C; no PostgreSQL connection,
disposable database, live benchmark, PBP optimization, MEM-03 or operational apply is run.
MEM-02A offline differential results remain their own earlier gate. Newly executed comparative
and original-bound legacy QA are recorded separately in the contract document.


## 22. MEM-02B.1 comparative integrity hardening

The accepted MEM-02B architecture is retained. The five review findings are addressed only in
the separate comparative diagnostic package, tests and documentation: actual six-attempt
campaign custody, strict receipt/lifecycle/semantic consistency, depth/PBP population accounting,
reviewed future authorization/integration evidence and comparable environment observations.
See the MEM-02B.1 normative section in the comparative contract document for the exact state
machine, schema versions and offline QA evidence. Earlier comparative schemas/artifacts remain
preserved but cannot satisfy the new campaign contract. profiling_run_v1_1 and performance
thresholds are unchanged. MEM-02A source/patch/tests and the legacy profiler remain frozen.
No MEM-02C, PostgreSQL connection, live profiling, PBP optimization or operational apply is run.

## 23. MEM-02B.1 final offline acceptance (REC-07)

REC-07 PASS at 2026-12-05T05:42:00.834674+00:00. The [comparative contract](player_identity_remediation_memory_comparison_v1.md)
records REC-01 through REC-08A, final schemas, corrected hardware observation, exact QA evidence
and publication boundaries. MEM-BF001 through MEM-BF005 are accepted offline; MEM-REC-F001 is
resolved. The final comparative suite passed 215 tests; 1,207 recovered non-comparative regression
results remain bound to their reviewed implementations. Six existing synthetic receipts were
independently revalidated locally by the offline comparator as SYNTHETIC_ONLY. No measured
production improvement is claimed. All performance thresholds and the frozen MEM-02A source
remain unchanged. The current comparison manifest and receipt versions are v1_2.

The next step is separately authorized publication preparation and exact commit/checkout binding,
then MEM-02C.1 disposable environment readiness. Neither the publication inventory nor offline
acceptance authorizes a PostgreSQL connection, live comparison, MEM-03 or operational apply.
CRD-F012 and CRD-F013 remain OPEN. REC-08A updates documentation only; the original tested
inventory and receipts remain preserved, with their true pre-publication HEAD and file bytes.
