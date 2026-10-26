# NFLQuant — PP-03 CP3.1: Canonical Player Identity Synchronization Contract V1

**Status:** Approved design baseline — implemented in PP-03 CP3.2.
Operational identity synchronization remains pending CP3.3 authorization.
**Architecture:** L0 immutable `player_stats_weekly` snapshots → existing `core.player` / `core.player_external_id`; prerequisite for L1 canonical player-game publication.  
**DB baseline:** Alembic `8ea40b1635c2` (PP-03 CP2 installed); **no migration proposed in CP3.1**.  
**Contract identifier (proposed):** `player_identity_sync_v1`.

## 1. Verified evidence and boundaries

The initial, **fixed historical audit snapshots** are `(2024, 53)`, `(2025, 54)`, `(2026, 57)`. These are reproducible examples, **not** hard-coded season/run defaults. The 2026 snapshot is partial because the season is in progress.

| Measure | 2024 | 2025 | 2026 | Total |
| --- | ---: | ---: | ---: | ---: |
| Source player-game rows | 18,983 | 19,422 | 7,377 | **45,782** |
| Mapped GSIS player-game rows | 18,956 | 19,400 | 7,358 | **45,714** |
| Non-null GSIS without canonical mapping (rows) | 5 | 0 | 12 | **17** |
| Anonymous `source_player_id IS NULL` | 22 | 22 | 7 | **51** |
| Missing game mapping | 0 | 0 | 0 | 0 |
| Missing team mapping / team not in game | 0 | 0 | 0 | 0 |

The **17 rows** correspond to **8 distinct GSIS identities**, not 17 distinct players. Cross-referencing both NFLverse depth-chart RAW eras returned **no GSIS→ESPN crosswalk candidate for these eight**. That result does **not** prove no ESPN ID exists elsewhere, nor does it prove absence of a preexisting ESPN-only `core.player` record. Names, positions, and teams are descriptive evidence, not identity keys.

| GSIS | Source name | Affected rows | Position (audit) | Seven-stat offensive production |
| --- | --- | ---: | --- | --- |
| `00-0037319` | Faion Hicks | 2 | CB | zero |
| `00-0038666` | DJ Coleman | 1 | DE | zero |
| `00-0039617` | Jacob Kibodi | 1 | RB | **3 targets, 1 reception, 15 receiving yards, 5 carries, 24 rushing yards** |
| `00-0039640` | Khalid Duke | 1 | DE | zero |
| `00-0041320` | Kenneth Harris | 2 | CB | zero |
| `00-0041363` | James Thompson Jr. | 4 | DT | zero |
| `00-0041400` | Gabe Rubio | 3 | DE | zero |
| `00-0041439` | Blake Miller | 3 | OT | zero |

## 2. Scope

**In scope:** Read-only preflight of selected successful RAW snapshots; deduplicate missing identities by GSIS; collect exact RAW provenance; classify existing/new/ambiguous identity matches; produce a deterministic reviewable plan; explicitly approved, transactional attachment or creation of canonical identity mappings; idempotency and post-apply verification; failure reporting and audit evidence.

**Out of scope:** NFLverse extraction/backfill; mutation of RAW rows or observation history; guessing ESPN IDs; name-only joins or automatic merges of `core.player`; artificial IDs for anonymous rows; canonical statistical publishing or activation; changing game/team identifiers, source statistics, injuries or roster state; retrospective pre-kickoff availability claims.

**DB changes:** No changes to `core.player`, `core.player_external_id`, other existing tables, or Alembic. Authorized inserts into existing `core.player` and `core.player_external_id` are CP3's only identity business-data writes. Operational ingestion-run bookkeeping may use existing `meta.ingestion_run` if the implementation adopts it; no new schema is required.

## 3. Existing identity contract — must reuse, not duplicate

- `core.player(player_id BIGINT PK, created_at)` is a minimal canonical entity: there is **no canonical name/position/roster column** to populate or infer.
- `core.player_external_id(player_external_id, player_id FK, namespace, external_id, created_at)` permits only namespaces `gsis` and `espn`; `(namespace, external_id)` is unique.
- `src/nfl_quant/core/players/identity.py` implements `PlayerStore.lookup/create/attach` and `resolve_player()`. `PlayerStore` obtains `pg_advisory_xact_lock(736241901)` and checks ID ownership after conflict-safe insertion.
- **Caution:** `resolve_player()` **creates a new player when no mapping exists**. Calling it during a read-only preflight or for an unapproved GSIS would violate this contract. Only use it in an explicitly approved guarded write path, or call `PlayerStore` primitives with the same locking discipline.
- One GSIS maps to exactly one canonical player. A canonical player may hold verified identifiers from both namespaces. Conflicting existing ownership **never** triggers an automatic merge, reassignment, delete, or update.

## 4. Snapshot and identity selection

1. Selection is explicit `(source_id, source_partition_season, ingestion_run_id)` for one or more seasons, or a deliberate `latest-succeeded` mode that **resolves and pins** the exact run ID before producing a plan. Never take the union of all RAW semantic versions.
2. Validate `meta.ingestion_run`: exists, `dataset_name='player_stats_weekly'`, `status='succeeded'`, matching `source_id`, season listed in its parameters, and completed; observation membership and RAW records must match that source/season. A run covering multiple seasons is eligible for a chosen partition **only if its observation slice is complete and valid**.
3. Use `raw.nflverse_player_stats_weekly_observation` to select precise rows and `raw.nflverse_player_stats_weekly` for source IDs/metadata. No `MAX(raw_player_stats_id)` or inferred latest row per player.
4. Detect duplicate `(source_game_id, source_player_id)` in a selected snapshot, and invalid/blank non-null external IDs. Detect disagreement of source game, team, season and already available canonical mappings as integrity diagnostics.
5. Candidate identity grain is **one `(namespace='gsis', normalized_external_id)` across all selected source rows**, not one row per week or one per season. Track each candidate's referenced RAW record IDs, seasons, games, names and source hashes; do not mistake multiple appearances for different players.
6. For this specific NFLverse source, valid ID format is audited with `^00-[0-9]{7}$`; an unexpected format is **review-required**, not silently rewritten or permanently assumed universal to all future identity namespaces.
7. `source_player_id IS NULL` is an `anonymous` classification, not an onboarding candidate. Preserve all 51 audited anonymous RAW rows unchanged; do not create core players for them.

## 5. Resolution precedence and classification

| Classification | Evidence | Action |
| --- | --- | --- |
| `already_mapped` | Exact GSIS lookup returns one `core.player_id` | No-op; report stable mapping |
| `link_existing_verified` | Missing GSIS, but independently verified cross-namespace/identity evidence identifies **one** existing player | Explicitly approved `attach('gsis', id, existing_player_id)` |
| `new_gsis_candidate` | Valid unmapped GSIS with consistent authoritative source evidence; no verified existing player candidate | **Review required; no automatic create** |
| `identity_conflict` | Reliable evidence maps candidate to different canonical players, or a concurrent conflicting mapping appears | Block and report; no merge |
| `insufficient_evidence` | Missing trustworthy candidate evidence or materially contradictory source identity | Block; keep unmapped |
| `invalid_gsis` | Malformed/nonconforming source identifier | Block pending explicit resolution |
| `anonymous` | Source player ID is NULL | No creation; excluded from per-player synchronization |

A repeated name across players or a changed spelling is **not** reliable linkage evidence. Teams and positions are validation signals only; trades, roster changes and positional changes are not automatically conflicts. Evidence suitable for `link_existing_verified` is an explicit trusted GSIS↔ESPN mapping or another reviewed authoritative mapping to a known `core.player_id`, not a fuzzy name match.

**Decision for GSIS-only candidates:** An NFLverse GSIS identifier is strong primary source evidence to define a *new GSIS-linked canonical player*, but it cannot mathematically exclude a previously-created ESPN-only duplicate when no crosswalk exists. Therefore creation is an **explicit per-GSIS operator-approved decision**, with documented evidence, checks for known contradictory mappings, and acknowledgement of residual duplicate risk. It is never automatic on discovery. Unapproved candidates stay pending and block full canonical publication. The eight audited GSIS IDs are **not implicitly approved** by this contract.

### Cross-namespace ambiguity protection

The synchronization workflow must block automatic identity
resolution when:

- One GSIS identifier is associated with multiple ESPN identifiers.
- One ESPN identifier is associated with multiple GSIS identifiers.
- A proposed canonical attachment target already owns another
  GSIS identifier.

Relevant reverse crosswalk evidence outside the selected
player-stat snapshots must also be considered.

Contradictory evidence must be included in deterministic
plan fingerprints and requires separate review.

No conflicting cross-namespace relationship may be resolved
through name similarity, arbitrary source precedence,
automatic canonical-player merging, or silent reassignment.

## 6. Deterministic preflight and approval plan

**Default operation is READ ONLY.** Output a stable human-readable report and optionally a machine-readable plan. The plan includes:

- `contract_version`, `resolver_version` and selection `(source_id, season, ingestion_run_id)` for each scope item;
- identity `(namespace, external_id)` with proposed action `NO_OP`, `ATTACH_EXISTING`, `CREATE_GSIS_ONLY`, or `BLOCK`;
- exact canonical `player_id` when linking to an existing row; **never a fabricated future ID** when creating;
- source provenance references: selected run IDs, RAW record IDs and semantic hashes; per-identity row counts, affected seasons/games, names/positions as **non-key descriptors**;
- evidence basis, conflicts/uncertainties, operator decision status, plan creation timestamp, and deterministic `plan_fingerprint` over canonicalized semantic plan content (exclude creation timestamp and incidental output paths).

Plan application requires an **explicit approval manifest** identifying each GSIS, approved action and (for attachment) target `player_id`, with an operator review record; an exact plan fingerprint/selection is required. Consent to run CP3 is not implicit approval to create every missing candidate. A whole-plan approval is acceptable only if each GSIS/action is individually enumerated. Never auto-approve based on name/position/zero stats.

A later source snapshot, changed mapping, newly found crosswalk, changed identity evidence, or plan mismatch **invalidates the approval until refreshed and re-reviewed**. No background auto-apply. No partial silent subset: rejected/conflicted candidate actions prevent an all-or-nothing approved batch; explicit smaller approved batches are permitted with their own plans.

## 7. Approved application / concurrency

1. Verify intended database and explicit `--apply` plus reviewed plan/approval; dry-run must issue **no write statements**, including metadata bookkeeping.
2. Start a transaction; construct `PlayerStore(connection)` to acquire the established player-identity advisory lock **before rechecking mappings and evaluating writes**. Use a consistent database snapshot, or re-read/revalidate all relevant mappings under this lock so a stale plan cannot mutate data.
3. Recheck complete pinned source snapshot eligibility, candidate provenance, selected data/mapping fingerprints and exact approved actions. Abort the entire batch on any stale evidence or conflict.
4. `already_mapped` must remain a no-op and return its existing ID. For `ATTACH_EXISTING`, validate the referenced canonical player and external evidence, then attach only the approved GSIS using `PlayerStore.attach`. For `CREATE_GSIS_ONLY`, ensure there is still no GSIS mapping or verified contradictory existing identity, then call `PlayerStore.create()` and `PlayerStore.attach()` **within that same transaction**.
5. Check the post-write exact ownership of each GSIS mapping; if a conflict or insertion failure occurs, rollback all changes. A retry after a successful commit must create **zero** new players and zero new GSIS mapping rows.
6. If using `meta.ingestion_run`, record source/scope/plan digest, outcome and exact counts. Arrange failure metadata so it does not leave fabricated successful writes; never treat an interrupted `running` record as success. Application business-data changes and success bookkeeping must be atomic.
7. No `UPDATE` of existing external-ID ownership, no `DELETE`, no merge and no mutation of RAW, game, team or statistical-publication tables.

**Safety invariant:** A DB uniqueness constraint alone prevents assigning the *same GSIS* to two players; it does **not** prevent duplication of a person who was previously entered under an unknown ESPN-only identity. Preserve this limitation prominently in the audit report.

## 8. Observable reports and acceptance criteria

Preflight output, grouped by season/run and deduplicated GSIS:

- `source_rows`, `identified_rows`, `anonymous_rows`, `already_mapped_rows`, `unmapped_rows`;
- `distinct_unmapped_gsis`, counts of `new_gsis_candidate`, `link_existing_verified`, conflicts and invalid IDs;
- listed GSIS IDs with evidence, reviewed actions and impacted player-game rows;
- source run eligibility, unsupported IDs and provenance mismatches.

Apply output:

- `mapped_existing_noops`, `gsis_attached_to_existing_players`, `new_canonical_players`, `new_gsis_links`, `blocked`, `source_rows_affected`, `transaction_committed` and recorded plan/approval fingerprint;
- read-only re-audit of the same pinned snapshots, explicit check of any previously established GSIS→player mappings unchanged, and a second-run idempotency check.

**Acceptance for the initial fixed audit corpus:** after separately approved resolution of all eight GSIS identities, `17 → 0` non-null GSIS-unmapped player-game rows; `8 → 0` unmapped distinct GSIS; 51 anonymous source rows **remain**; all game/team checks remain 0; existing 45,714 mapped records preserve original canonical ownership. Counts can change if a new 2026 source run is selected; compare each preflight to its pinned run, never to an obsolete hard-coded snapshot.

**Exit behavior:** dry-run/preflight may finish with findings and no writes; apply with any unexpected unresolved or conflicting identity exits nonzero without partial commit. A verified no-op apply returns success with zero created/attached. Never report "complete" if any non-null GSIS remains unmapped for the requested scope.

## 9. Testing requirements for CP3.2

- Pure deterministic source-run pinning and eligibility checks, including wrong dataset, source, season, partial/failed/running run.
- NULL GSIS never creates a player; malformed IDs review-required; zero offensive stats do not suppress valid GSIS candidates.
- Deduplication: eight audited candidates / seventeen affected rows; one GSIS across many games/seasons makes at most one player.
- Existing mapping no-op, independently verified existing ESPN-linked player attachment, explicitly approved GSIS-only creation; no name-only match or silent merge.
- Conflicting GSIS/ESPN mappings, conflicting approval actions, missing canonical target, stale plan and mapping changes all abort atomically.
- Dry-run leaves `core.player`, `core.player_external_id`, `meta.ingestion_run` untouched.
- Realistic mock of `PlayerStore` advisory lock; SQL-level idempotence and conflict-safe attachment; repeat apply introduces no new rows.
- Rollback on mid-batch failure (including player create succeeded but attach failed), no orphan player rows and no partial mapping writes.
- Post-apply ownership reconciliation and full pre/post canonical mapping comparison for already-mapped identities.
- Distinguish unit/mock tests from integration tests with **approved disposable PostgreSQL**; no destructive tests on operational DB.
- Ruff lint/format, focused and full pytest, diff check; PR review; **no automatic operational apply**.

## 10. Temporal and downstream policy

Ingestion-run and RAW observation timestamps indicate when **NFLQuant observed** source values, not when the historic game was played or when NFLverse first published its IDs. Identity onboarding `created_at` in 2026 does **not** make GSIS resolution prospectively available in 2024.

Identity mappings are currently *not bitemporal*. Therefore, adding a new GSIS mapping can change current resolution of an old selected RAW run. CP4 must pin `resolver_version` and `resolution_fingerprint` in publication manifests, plus exact canonical IDs in publication membership; never pretend recomputing an old snapshot with today's mappings recreates historical identity knowledge.

CP3 does not publish a `player_game_stats_version`, publication, member, issue or active pointer. Approval to create identities does not imply approval to publish results.

## 11. Delivery and checkpoint handoff

- **CP3.1:** Finalize this design and explicitly record whether operator-reviewed GSIS-only creation is permitted; no DB writes.
- **CP3.2:** Implement a general reusable read-only preflight and explicit-approval synchronization path using existing identity primitives. Produce a PR with tests and documentation. No operational execution during implementation.
- **CP3.3:** After independent code review and user approval, run controlled synchronization, verify eight identities (or refreshed scope), audit prior mappings and idempotency; then proceed to CP4.

**Recorded architectural decision:**

GSIS-only canonical identity creation is permitted when a valid,
authoritative GSIS identifier has no trustworthy existing canonical
mapping and no contradictory identity evidence.

Each creation requires explicit per-GSIS operator approval,
documented evidence, and acknowledgement of the residual risk
of an unidentified ESPN-only duplicate.

No automatic identity creation, player merging, or operational
synchronization is authorized by this contract alone.