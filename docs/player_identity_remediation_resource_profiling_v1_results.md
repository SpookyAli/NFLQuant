# Resource Profiling Acceptance & Findings — PP-03 CP3.3b.8B.1

Acceptance date: 2026-12-04. **PROF-02B BASELINE — ACCEPTED; PROF-03 DETAILED PROFILE — ACCEPTED.**
Offline verification of the two preserved live runs establishes live semantic equivalence
for this pinned scope and supports memory/runtime attribution. CRD-F012 and CRD-F013 remain
OPEN for optimization and acceptance. This checkpoint changes documentation only.
No live workload, PostgreSQL query, external retrieval, optimization or operational apply
was performed during acceptance/publication.

## Exact measurement provenance

Repository: `SpookyAli/NFLQuant`; existing PR [#50](https://github.com/SpookyAli/NFLQuant/pull/50),
base `main`; branch `feat/player-identity-remediation-resource-profiling-v1`.
Worktree: `D:\PycharmProjects\NFLQuant\tmp\pp03-resource-profiling-v1`.
Verified remote-main baseline: `cf8e41d3872ba7303f0676462ee44b21809c644c`.
Accepted measurement implementation: `575ce5ed7d464fc4632a3301f65b325ecbe9e644`.
Both preserved input bindings name that exact implementation and the same accepted source
and diagnostic byte populations. The later documentation publication commit does not change
those execution-time receipts or their HEAD values.

The original runs are relative to the worktree:

- Baseline: `tmp/prof02-2ca09efbafbf463ca11427538be6c4dd`.
- Detailed profile: `tmp/prof03-80ac3ac5da8e4ac59e3462776d4d4750`.

Source ID is 1; selected ingestion runs are 2024:53, 2025:54, 2026:57. The exact eight-ID
candidate filter is bound by the checked reports and acceptance receipt. Both runs include
45,782 selected player-stat observations, 2,750 distinct selected GSIS IDs, 9,819 mappings,
6,338 canonical players, 676 games and 33 teams. There are eight pending/selected candidates,
17 unmapped identified appearances, and eight BLOCK dispositions.

Discovery report creation clocks: baseline `2026-12-04T18:55:44.777704+00:00`;
profile `2026-12-04T19:25:53.401070+00:00`. These are report clocks, not exact invocation-start timestamps.

## Custody and acceptance gates

Verification ran under the accepted `no_database()` engine/connection/PlayerStore/network
tripwires. No database engine was constructed. Accepted `capture_custody()`,
`verify_implementation_bytes()`, `verify_inventory()`, `semantic_compare()` and profile
`verify_prior_profile()` were used. Baseline gates were independently reconciled using
accepted `reconcile()`/`outcome()` because the prior-profile validator intentionally accepts
profile receipts only. No artifact was edited to make a baseline look like a profile.

For each run: the pinned completion digest was recomputed excluding only its own digest;
the exact 14 public substantive artifacts passed population, path, size and SHA256 checks;
worker-result/measurement consistency and all initial/final input bindings matched.
Resource reconciliation was independently recomputed at worker and root levels, including
required observations and sticky violations. Verified actual worker identity, monitored
startup release, process-tree/native termination, zero launcher exit, no stop reason,
measurement/artifact completion and semantic MATCH all passed. Optional post-exit counters
were present in both runs. No resource violations or invalid observations were found.
`automatic_progression=false`; receipt eligibility is not operational authorization.

Each preserved worker records one protected connection with all five markers:
`readonly`, `statement_timeout`, `lock_timeout`, `verify_readonly`, `verify_isolation`.
The accepted session uses REPEATABLE READ / READ ONLY and unchanged 15-second statement
and 2-second lock timeouts. This acceptance reads the preserved markers; it does not open
a connection to repeat those checks.

| Identity | Baseline | Detailed profile |
| --- | --- | --- |

| Summary fingerprint | `6cbfb0922e0110690320359eb1eea2b4454ca1dd47864ca2bde5df97f21a3635` | `50c1e1a3d279a9e6b0a17495af88db885f7324b19357beb74bebcd26aa8789d8` |

| Artifact inventory SHA256 | `04603e9e2156f83cb8c18a5416556481ca84069fb5fac10522fc00a32d8d7c56` | `80ff11fa637ebea80e2e0ab8106ab0f72fbb3a1090f2d2be8f394aea0a043f17` |

Common input-binding fingerprint: `72c4ee3de085eda559f24f76f06d1a3bc83e7ab0ed8177a9490ee2c492672e3d`.

Historical archive: `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp3363`.
Its inventory is anchored to
`545dc63bc46a242473d10c84f30a15ff7153d5ea6827211e31e4a41e283ce83a`;
all nine recorded files retain their exact sizes/SHA256s. Neither that inventory nor any
historical evidence file was regenerated. The manifest remains
`nflquant_cp3363_evidence_zwso21b4/qa_evidence_manifest.json`; historical report references
remain `nflquant_cp3363_batch04_05_gay1fnbm/discovery_run_1.json` and `discovery_run_2.json`.

Accepted `validate_discovery()` runs through the semantic comparison utility on both live
reports and both historical reports. Baseline versus profile and each versus each historical
report match over the complete report except **only `created_at`**. This includes exact
membership, dispositions, counts, coverage, diagnostics, evidence/dependency/identity state
and business fingerprints. Applicable embedded fingerprints are recomputed by accepted
validation. The compact report omits source snapshot bytes, so that snapshot fingerprint
is compared exactly, not claimed independently recomputed. All eight candidates remain
BLOCK; every safety field is false or zero, including database mutation requests, identity
writes, approval/plan generation, external retrieval and operational authorization.

| Shared business fingerprint | Value |
| --- | --- |

| `dependency_fingerprint` | `a5efac6e86d108d1d5352b68b92be6d934450c959c975ef760b82d3a177c7179` |

| `discovery_fingerprint` | `a0da508bf6d5fbe3d48db166b689e06f1ca6a711b3a7e04c7b27f75c5d460767` |

| `external_evidence_fingerprint` | `35fcd18ebb422ea4915161ff8900154129128920450795bc609ed33c8817b2ad` |

| `identity_state_fingerprint` | `4467874eeb54c555a27d5037d0aa7d65e31ea99db28bdf86820b40e9da1d08d6` |

| `source_snapshot_fingerprint` | `339c9e6a845c2ae15763ab4b48674f79094e09987f84cd2e55d5f8da7e06d84b` |

## Recorded environment and diagnostic configuration

Both runs record Windows, Python 3.14.6, SQLAlchemy 2.0.54, psycopg 3.3.6, pytest 9.1.1 and
Ruff 0.16.8. Native Windows working-set/private-memory/available-memory/CPU counters and
suspended-launcher Job Object containment were enabled. Server CPU, Python allocation
tracing and whole-discovery tracemalloc were not measured.

CPU model, core count, installed physical RAM, storage and PostgreSQL server hardware were
**not recorded in the preserved environment artifacts**. They cannot be reconstructed as
measurement-time facts from the current host. Available-memory observations are not total
installed RAM; no hardware specification is invented here.

Both runs use identical operator-supplied diagnostic limits:

| Setting | Value |
| --- | --- |
| Overall wall budget | 900 seconds |
| Worker process budget | 12,288 MiB |
| Minimum available physical memory | 8,192 MiB |
| Nominal sampling interval | 100 ms |
| Monitored startup deadline | 30 seconds |

These are diagnostic safeguards, not production budgets or hard OS resource enforcement.
Native peak working set is a lifetime high-water mark; private-byte peak is the maximum
observed value, not an exact transient maximum. Sampling is nominal rather than an exact
100-ms schedule. Parent elapsed includes preflight/startup/work/custody/substantive I/O
through final reconciliation; the final seal write itself is excluded.

## Independently recomputed baseline/profile measurements

All calculations below use preserved JSON values; MiB = bytes / 1,048,576. Rounded display
values do not replace full-precision local evidence.

| Measurement | Baseline | Detailed profile |
| --- | ---: | ---: |

| Overall elapsed (s) | 350.4825534 | 354.3585660 |

| DISCOVERY inclusive wall (s) | 346.1783 | 349.9818 |

| DISCOVERY CPU (s) | 144.3906 | 151.2969 |

| Native lifetime peak working set (MiB) | 8239.38281 | 8239.44531 |

| Sampled private peak (MiB) | 8743.74609 | 8747.75781 |

| Memory samples | 3459 | 3497 |

| Highest sampled working set (MiB) | 8231.29688 | 8234.03125 |

| Independent PBP batch wall (s) | 241.8757 | 242.4209 |

Both highest sampled working sets occur with `DISCOVERY / LOAD / S09` active.
Profile minus baseline: overall +3.8760126s; DISCOVERY wall
+3.8034815s; CPU +6.90625s; native peak
+0.06250 MiB; sampled private peak +4.01172 MiB.
These are two observational runs, not repeated randomized measurements or a statistically
isolated instrumentation overhead estimate. Database/cache/host scheduling effects are not isolated.

## CRD-F012 — primary memory bottleneck attributed; optimization OPEN

The peak recurs in reverse depth-chart retrieval in both modes. Detailed-profile native
working-set boundaries and sampled stage maxima are:

| Boundary | Working set (MiB) |
| --- | ---: |

| S08 first entry | 834.28125 |

| S08 last exit | 4929.32812 |

| S09 first entry | 4071.02734 |

| S09 last exit | 8162.35938 |

| LOAD last exit | 4201.41406 |

| S09 sampled maximum | 8234.03125 |

| S13 sampled maximum | 4709.57422 |

First entry and last exit aggregate across repeated stage calls, not one contiguous
per-query window. Peak subtraction is not object allocation accounting. S13 has a lower
sampled maximum than S09; this does not prove the planner has no material memory cost.

| Depth query population (same in both runs) | Rows |
| --- | ---: |

| `Q_DEPTH_weekly_direct` | 36,003 |

| `Q_DEPTH_snapshot_direct` | 965,732 |

| `Q_DEPTH_weekly_reverse` | 36,003 |

| `Q_DEPTH_snapshot_reverse` | 965,871 |

| Direct total | 1,001,735 |
| Reverse total | 1,001,874 |
| Total consumed query rows | 2,003,609 |
| Unique retained physical records | 1,001,874 |
| Additional reverse records beyond direct population | 139 |

Accepted `synchronization/source.py:load_inputs()` retains full direct result rows in a list,
then builds `evidence[(era, raw_depth_chart_id)]` over those full rows. Reverse queries retain
the same GSIS set and add discovered ESPN IDs through the existing OR predicate. Thus the
direct physical population is included in reverse discovery; the two consumed populations
are not disjoint. Each reverse result is materialized with `.mappings().all()` while direct
rows and the evidence dictionary remain alive. Replacing an evidence value does not release
the old full row still retained by `direct`. Full RAW payloads/row representations and
subsequent compact projections can coexist. Duplicate physical rows still undergo exact
consistency checks before replacement.

The measured S09 peak plus this unchanged materialization/overlap behavior supports
**overlapping full direct/reverse result materialization and simultaneous retained
representations as the primary memory bottleneck**. It does not assign exact bytes to
Python objects, driver buffers or payloads, nor establish a memory leak. Unique membership
is 1,001,874; 2,003,609 counts consumed query rows, not distinct physical records.
CRD-F012 remains OPEN until a separately reviewed optimization passes semantic and resource acceptance.

## CRD-F013 — primary runtime bottleneck attributed; optimization OPEN

| PBP coverage measurement (same in both runs) | Value |
| --- | ---: |

| RAW versions inspected | 408,647 |

| Eligible versions | 408,647 |

| Noneligible versions | 0 |

| Matching field occurrences | 70 |

| Event occurrences | 41 |

| Derived occurrences | 29 |

| Matching RAW versions | 41 |

| Matching distinct plays | 41 |

| Registered fields | 48 |
| Field-state evaluations (408,647 × 48) | 19,615,056 |
| Nonempty batches | 205 |
| Total batches | 206 |
| Terminal empty batch | true |
| Batch size | 2,000 |
| Maximum scanned versions | 500,000 |
| Remaining scan capacity | 91,353 |
| Matching-reference cap | 20,000 |

Coverage is complete for this accepted bounded scope; diagnostics are empty. Capacity
headroom is not a guarantee for larger historical populations or future revisions.

| Independent PBP batch envelope | Baseline (s) | Detailed profile (s) |
| --- | ---: | ---: |

| Execute | 196.8130 | 197.4685 |

| Consume | 21.9513 | 21.7241 |

| Python/transaction/instrumentation remainder | 23.1114 | 23.2283 |

| Total batch wall | 241.8757 | 242.4209 |

Detailed-profile `RAW_ALL` inclusive wall is 242.7339s.
PBP batches account for 69.2667% of DISCOVERY wall;
execute envelopes account for 81.4569% of PBP batch wall
and 56.4225% of DISCOVERY wall.

PBP query execute envelopes are the **dominant measured runtime bottleneck**. Execute is
client-observed elapsed time around the query call: it may include server work, network,
driver conversion and buffering. It is not pure PostgreSQL server CPU or independently
measured server execution time. Consumption may include additional driver/materialization
work; the remainder combines Python inspection, nested transaction/control and instrumentation.
No server plan, server CPU, allocation profile or independently isolated I/O breakdown was collected.

CRD-F013 remains OPEN. Reducing current query execution cost and establishing scalable
historical coverage capacity are separate acceptance questions; neither is implemented here.

## Nested stages and serialization interpretation

S19 records **413 calls = 1 enclosing inspector + 206 SQL execute +
206 result-consumption measurements**. Its same-label nested inclusive aggregate is
461.7047s, exceeding actual DISCOVERY wall
(349.9818s). That aggregate counts nested time more than once; it is
not elapsed PBP runtime. Use independently summed batch envelopes and `RAW_ALL` above.
Its exclusive aggregate is 242.4220s. Existing metric identifiers
and instrumentation remain unchanged.

Detailed-profile existing canonical serialization observations:

| Category | Calls | Characters | Inclusive wall (s) | CPU (s) |
| --- | ---: | ---: | ---: | ---: |

| `JSON_aggregate` | 3 | 501,490,541 | 10.1023 | 10.0312 |

| `JSON_record_or_other` | 1,122,381 | 526,050,168 | 9.2677 | 8.7188 |

These count characters returned by existing canonical serialization, not UTF-8 encoded
byte lengths, process memory or retained object sizes. Aggregate and per-record forms can
represent overlapping content and repeated work. No extra RAW reserialization was performed
for acceptance. Encoding is not independently timed; the recorder does not establish an
object-level memory breakdown. Serialization contributes measurable work without replacing
the primary S09 memory and PBP execute-envelope findings.

## Findings registry and next workstreams

| Finding | Supported conclusion | Status / acceptance boundary |
| --- | --- | --- |
| CRD-F012 | Overlapping direct/reverse full depth materialization and retained representations dominate the observed memory peak | OPEN; optimization and resource/semantic acceptance pending |
| CRD-F013 | PBP execute envelopes dominate measured runtime; scan-capacity limits remain a separate concern | OPEN; execution-cost and historical-capacity optimization pending |
| PROF-04 | Additional full-discovery targeted repeat is unnecessary for current attribution | DEFERRED / NOT REQUIRED FOR CURRENT ATTRIBUTION |

**CP3.3b.8B.1-M — Discovery Memory Optimization**: investigate genuinely bounded depth
retrieval, incremental deduplication and early release of full RAW representations.
Preserve physical duplicate consistency checks, exact source membership, GSIS/ESPN
ambiguity/conflict protections, deterministic semantic reports and all business fingerprints.
A later change requires independent regression/equivalence and measured memory acceptance.
No streaming/representation change is implemented or pre-approved by this result.

**CP3.3b.8B.1-P — Historical PBP Coverage Optimization**: investigate SQL projection,
separately authorized query-plan diagnostics, historical scan scalability, versioned PBP
identifier/coverage inventories and incremental validation contracts. Completeness,
schema-drift detection, source revisions and invalidation/version guarantees must remain
explicit. Distinguish present query cost from capacity beyond 500,000 versions. This is a
proposal, not authority for new tables, indexes, migrations, ingestion or SQL changes.

**PROF-04 — DEFERRED / NOT REQUIRED FOR CURRENT ATTRIBUTION.** Existing targeted mode
repeats the complete accepted discovery workload; it is not an isolated PBP-only scan.
Retain it as a conditional, separately authorized capability if later evidence warrants it.
No PROF-04 execution or automatic progression occurred here.

Operational blockers remain: all eight identities are BLOCK; unresolved identity/evidence/
dependency findings are unchanged. Resource optimization acceptance, any later readiness
review and explicit operational authorization remain separate. No approval manifest,
executable remediation plan or identity writes are authorized. CP3.3b.8B.2 and transactional
apply have not begun.

## Separate immutable acceptance archive

Archive root: `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp338b1_profiling_888f3edd51c54cf9b586a031d7a22e20`.

It contains 32 byte-identical reviewed public copies (16 per run: the 14 substantive
artifacts plus inventory and completion seal), and one derived `offline_acceptance.json`.
Private `_` IPC, RAW inventories, credentials/configuration and generated worker scratch
files are excluded. Original live directories, including private IPC, remain intact.
The two copied run inventories also pass accepted `verify_inventory()` independently.

Acceptance inventory: `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp338b1_profiling_888f3edd51c54cf9b586a031d7a22e20\acceptance_inventory.json`;
4,451 bytes; SHA256 `00f308a66b218ced6b616e233a2baaf487465ad87d45998be3a7e532978c3841`.
It enumerates 33 files and excludes itself to avoid a self-hash cycle.
Derived receipt: `D:\PycharmProjects\NFLQuant\outputs\player_identity\acceptance\cp338b1_profiling_888f3edd51c54cf9b586a031d7a22e20\offline_acceptance.json`;
18,190 bytes; SHA256 `ce2de5104e69fb1ded2385ca2a8470588eb5d4e04c34f1662e0fbf8b906c87ca`.
These are integrity/consistency checks, not signatures or privileged-actor authentication.
All archive contents remain ignored and are not part of the Git commit.

Exact inventory below is relative to that root; root plus relative name is the exact path.

| Relative path | Bytes | SHA256 |
| --- | ---: | --- |

| `baseline/artifact_inventory.json` | 1780 | `04603e9e2156f83cb8c18a5416556481ca84069fb5fac10522fc00a32d8d7c56` |

| `baseline/custody_verification.json` | 15380 | `e24183800ca63b764a1669b2ee5924e6ef8b9456744699dc0860e7a370e73bad` |

| `baseline/environment.json` | 5626 | `d707dcc89ca0279fcd78b386560920f81a4e09521fe411876d3571c3f482feb6` |

| `baseline/measurement_summary.json` | 17822 | `419c1a66a6af6c08f7be41b12c76f1852a7d6fb34cad0360fce7dd519cc5c387` |

| `baseline/preflight.json` | 20085 | `caf03ee79a5fdbe1493783d85091d2c10f7cfee2aab42b1fc95f70920586ac1f` |

| `baseline/profiling_summary.json` | 10112 | `bd174e33dabc66998b6ad88a7a6271c6c8290a70e8d735a9ba1eb52ba09d916f` |

| `baseline/worker/custody_verification.json` | 22941 | `dcb9893e1d4d6e408dbe2340be29a4b973d831e7e491942e3adfb10a6bdd9c8f` |

| `baseline/worker/discovery_report.json` | 64375 | `62073207f891377a76216f7c03605a7cb35abf1d269fac9d5386cc9b48f705ea` |

| `baseline/worker/measurement_status.json` | 17756 | `adb008d3e2f0d84c6432b7db9bf281f8f6e80a976c5983c2682da4635c71f31e` |

| `baseline/worker/memory_samples.json` | 916909 | `4a96b5d4fdc1e1ce38c503c8baaa69441c4276e0b6e4f0995eca6b28fa4c0aac` |

| `baseline/worker/pbp_batch_metrics.json` | 46742 | `d792b4402e23e58549eb19e97c7f6d88dee8ba56e29cded726f41e94510defb3` |

| `baseline/worker/query_inventory.json` | 4796 | `e9a58ad0e54423a6135136bc288e9db4bfcb5c4a5894a1b021d867905973e6cc` |

| `baseline/worker/semantic_comparison.json` | 212 | `f0d78a0f4be7cb402aa4d652d2d1d4a761cce9b7bf56519a8fb205197ce5c1d6` |

| `baseline/worker/sql_summary.json` | 5474 | `0647c5794d2ba548c1af8783ea383be5780279b1b445950e11e27f74222b6324` |

| `baseline/worker/stage_metrics.json` | 13576 | `9461adaef472f8a2b3e6789eda48e0bf51c2d6a66196e573ef92fc8bd0d93125` |

| `baseline/worker/worker_result.json` | 8129 | `6d53cd6979ff7e37c887e76c3c24a9eb3f254d8beeaa3326b2bb7aac82b13e96` |

| `offline_acceptance.json` | 18190 | `ce2de5104e69fb1ded2385ca2a8470588eb5d4e04c34f1662e0fbf8b906c87ca` |

| `profile/artifact_inventory.json` | 1780 | `80ff11fa637ebea80e2e0ab8106ab0f72fbb3a1090f2d2be8f394aea0a043f17` |

| `profile/custody_verification.json` | 15380 | `e24183800ca63b764a1669b2ee5924e6ef8b9456744699dc0860e7a370e73bad` |

| `profile/environment.json` | 5626 | `d707dcc89ca0279fcd78b386560920f81a4e09521fe411876d3571c3f482feb6` |

| `profile/measurement_summary.json` | 17819 | `6d7334809f2d325b90459b32a2f00c41ca515edcf25fb602541417ba2b8dd273` |

| `profile/preflight.json` | 20088 | `ee1a815d73661db0bdcf589d887f036b71a85f64a6e2f972d75b86ee2966f7a9` |

| `profile/profiling_summary.json` | 10110 | `a53c1ed67cdcb71ee2279222e96e6be27523ac6629fcac4845570b09570ad01e` |

| `profile/worker/custody_verification.json` | 22941 | `dcb9893e1d4d6e408dbe2340be29a4b973d831e7e491942e3adfb10a6bdd9c8f` |

| `profile/worker/discovery_report.json` | 64375 | `827e0de1b9df3ea1d93ce4da83c09023f01591ad11fcc333bbde220466d77017` |

| `profile/worker/measurement_status.json` | 17754 | `09328eeacf63a32e430c75c433e7600a592eab91c26f7ff07e122202c401c50c` |

| `profile/worker/memory_samples.json` | 950707 | `6d69722a3d4df9047b5c409205163285c7043e347935768ecc3eca2bf0fb31bd` |

| `profile/worker/pbp_batch_metrics.json` | 46739 | `abbd0d44f4d95e3bfceeeb90097403794a6029b5130fe96f9898a70e97a79f87` |

| `profile/worker/query_inventory.json` | 4796 | `e9a58ad0e54423a6135136bc288e9db4bfcb5c4a5894a1b021d867905973e6cc` |

| `profile/worker/semantic_comparison.json` | 212 | `f0d78a0f4be7cb402aa4d652d2d1d4a761cce9b7bf56519a8fb205197ce5c1d6` |

| `profile/worker/sql_summary.json` | 5487 | `22b7e8cccb98bc4c06dfada1165b00399d35387aba40cf07fcb1b1cfc3953a43` |

| `profile/worker/stage_metrics.json` | 20296 | `2360394b5dd36993bd4ccb48c3e6d83c3f12f4b7ea5d79956d3a401d0766a730` |

| `profile/worker/worker_result.json` | 8129 | `a75c08d91f072e4fd90224b02740d6e842a1c662b2dc855503607ded47723cc2` |

## QA and preservation

Newly executed: offline seals/inventories, lifecycle/resource recomputation, pinned historical
custody, accepted report validation/comparison, numeric/documentation consistency and Git
whitespace/scope checks. No pytest or Ruff regression suite was rerun for this documentation-only
checkpoint. The accepted historical PROF-01.1 regression baseline remains:

| Historical gate (not newly executed) | Result |
| --- | --- |
| Focused harness | 126 passed |
| Remediation | 711 passed |
| Synchronization | 104 passed |
| NFLverse ingestion | 189 passed |
| Full pytest | 4,124 passed, one known warning |
| Ruff lint / focused format | Passed / 24 files already formatted |

The warning is joblib's Windows physical-core detection fallback to logical cores.
Earlier synthetic equivalence is preserved as historical QA; **live** semantic equivalence
here is separately established by the two preserved live reports and their pinned references.
No new test execution or live measurement is implied by the historical results.

The original checkout stays on `feat/player-identity-remediation-evidence-v1` at
`244786efdf19204c784414900fb9a9ae92e8c252`, with its staged empty blob and modified draft.
Draft SHA256 remains `8bf7283ee65a9a85273da3c1997ef19194fc0d35cd96d7749234c02ec52703d2`
(46,417 bytes); stash `6d82d16fe9b3108c644db54f8a372975dc8f81a6` remains present.
Original index bytes/status and the clean approval, coverage and planner worktree states
are preserved. Historical nine-file archive, original PROF-01/PROF-01.1 QA and live run
bytes remain unchanged. Diagnostic/production source and tests/migrations remain exactly
at accepted implementation contents; only this result and the design/runbook are published.

```text
PROF-02B BASELINE — ACCEPTED
PROF-03 DETAILED PROFILE — ACCEPTED
LIVE SEMANTIC EQUIVALENCE — VERIFIED
CRD-F012 PRIMARY MEMORY BOTTLENECK — ATTRIBUTED
CRD-F013 PRIMARY RUNTIME BOTTLENECK — ATTRIBUTED
CRD-F012 OPTIMIZATION — PENDING
CRD-F013 OPTIMIZATION — PENDING
PROF-04 — DEFERRED
PROFILING ACCEPTANCE — COMPLETE
NEW POSTGRESQL QUERIES — ZERO
OPERATIONAL DATABASE MUTATIONS — ZERO
PRODUCTION IMPLEMENTATION CHANGES — ZERO
OPERATIONAL APPLY — NOT AUTHORIZED
```
