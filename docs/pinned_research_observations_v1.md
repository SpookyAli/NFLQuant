# DR-08 — Pinned Research Observations V1

Research contract: `pinned_research_observations_v1`.
Evaluation class: **RETROSPECTIVE_RESEARCH**.

This pure adapter projects explicitly pinned player-stat snapshots into a verified,
unaffected mapped research subset, as asserted by the caller. It is not a PP-03
canonical publication, strict historical PIT dataset, prospective prediction or
proof of source/identity correctness. No source, file, database or network is
accessed by the calculation; no identity is created or resolved operationally.
Accepted PA-01 through PA-05 remain unchanged.

## Public API and exact inputs

Call `adapt_pinned_player_observations` from
`nfl_quant.research.player_observations.adapter`. All arguments are keyword-only:

    adapt_pinned_player_observations(
        snapshots=..., memberships=..., raw_rows=..., game_mappings=...,
        player_mappings=..., team_mappings=..., games=..., mapping_provenance=...
    )

The first seven inputs are iterables of mappings; `mapping_provenance` is one
mapping. Required projections are defined in `definitions.py`. Additional fields
are ignored except the explicitly optional RAW payload and insertion clock below.
Identifiers and statistical integers reuse PP-02's strict `integer` validator,
including supported NumPy integral normalization and boolean rejection.

| Input | Required fields |
| --- | --- |
| `snapshots` | source_id, source_partition_season, ingestion_run_id, dataset_name, status, source_row_count |
| `memberships` | source_id, source_partition_season, ingestion_run_id, raw_player_stats_id, observed_at |
| `raw_rows` | raw_player_stats_id, source_id, source_partition_season, ingestion_run_id, season, week, season_type, source_game_id, source_player_id, source_team, all seven statistics, source_record_hash, first_observed_at |
| `game_mappings` | source_id, external_id, game_id, verified, evidence_id |
| `player_mappings` | namespace, external_id, player_id, verified, unaffected, evidence_id |
| `team_mappings` | source_id, external_id, team_id, valid_from, valid_to, verified, evidence_id |
| `games` | game_id, season, season_phase, week, kickoff_at, home_team_id, away_team_id |
| `mapping_provenance` | mapping_snapshot_id, resolver_version, evidence_sha256 |

All source, run, RAW and canonical IDs are positive integers in [1, 2^63 - 1].
Seasons are integral in [1920, 32767]. RAW week is integral in [1, 32767]. Canonical
game week may be None or an integer in [0, 32767]; it must equal RAW week to accept
an observation. Game participants must differ. Canonical phases reuse `regular`,
`preseason`, `postseason`. Game metadata IDs are unique. Kickoff must be an aware
datetime representable in UTC; no kickoff or completion is inferred.

Text identifiers, evidence references and provenance strings must be nonblank and
are preserved exactly, without trimming, fuzzy matching or name-based inference.
SHA-256 references must be 64 lowercase hexadecimal characters. Verification and
unaffected flags require genuine Python booleans; False is a valid negative
assertion, not malformed input. Player namespaces are `gsis` or `espn`. PP-02
`source_player_id` matches only the exact `gsis` external ID. ESPN assertions can
expose conflicting ownership but never supply an inferred GSIS crosswalk.

Team validity endpoints are date objects or None, inclusive on the normalized
UTC date of game kickoff; reversed intervals are invalid. Supplied game/team
mapping keys are `(source_id, external_id)`; player keys are `(namespace,
external_id)`. Multiple aliases for one canonical entity are permitted. This
contract does not adjudicate a lookup key with multiple canonical owners by
choosing a convenient date interval or assertion.

## Snapshot pinning and structural reconciliation

A snapshot must assert `dataset_name="player_stats_weekly"` and `status="succeeded"`.
Exactly one snapshot is allowed for each `(source_id, source_partition_season)`.
An ingestion run (selected or original RAW provenance) may cover several partitions of the same source, but cannot
claim different source owners. `source_row_count` is a positive count for the
selected **partition slice**, not the whole multi-season ingestion run's counter.
A wholly empty set of snapshots/rows/memberships is permitted; an asserted
nonempty partition without its rows is not.

Every RAW row must belong to a selected partition, and every membership must
match that partition's exact selected run and RAW identity. RAW rows and selected
memberships must form the same set. Per-partition membership counts must equal
the declared source_row_count. RAW season must equal its partition.

Reject duplicate RAW IDs, duplicate memberships, repeated source/partition/hash
versions, and multiple selected versions at source/partition/game/player grain,
including NULL player identities. No union of historical versions, latest-ID
rule, arbitrary deduplication or fallback snapshot is used. A RAW row's original
insertion run may differ from the selected observation run, preserving PP-02's
A-to-B-to-A reobservation semantics.

The caller supplies trusted manifest and membership evidence. Reconciliation
checks the declared input bundle; it does not independently establish the source
run's success, export authenticity or upstream completeness. A reconciled subset
is not a complete canonical publication or proof of complete NFL team totals.

## Source statistics, payload verification and clocks

Reuse the seven PP-02/PA-01 fields: targets, receptions, receiving_yards,
receiving_tds, carries, rushing_yards, rushing_tds. Counts are nonnegative signed
32-bit integers; yardage is signed 32-bit. Missing/invalid values fail validation,
even on anonymous or otherwise excluded rows. Signed yardage, observed zeroes,
receptions above targets, and lateral yards/TDs without receptions remain valid.
There is no positive-production cohort filter, imputation or derived feature.

`raw_payload` is optional. If supplied, it must be a mapping and the existing
public pure `verify_player_stats_raw` function verifies PP-02 projections/hash.
No synchronization, preflight, apply or remediation operation is called.
`hash_validation` distinguishes:

- `payload_verified`: PP-02 normalized payload/projections reproduce the stored hash.
- `signed_zero_compatible`: the existing narrow JSONB `racr` signed-zero compatibility
  reproduces the original semantic hash. This does not prove original physical bytes.
- `reference_only`: raw_payload was omitted. The hash is a preserved reference with
  validated format; no independent payload/hash or projection/payload agreement is
  claimed. Supplied projections still undergo strict statistical validation.

A present null/invalid payload or mismatch fails; it never silently downgrades to
reference-only mode. Unknown payload fields participate in PP-02 semantic hashing.
No source hash is rewritten. Full payloads are not copied into research outputs.

RAW `first_observed_at` and membership `observed_at` must be aware datetimes;
membership observation cannot precede the semantic version's first observation.
They are emitted as `source_first_observed_at` and `source_observed_at`, normalized
to UTC. Optional RAW `ingested_at`, if present, must be aware and is preserved as
`raw_ingested_at`; if omitted, that field is None. Its database transaction clock
may precede the post-fetch observation clock, so no false event-time ordering is
imposed on it.

These clocks retain observation/insertion semantics. A 2024 game's version first
observed in 2026 remains a 2026 observation, permitted in this retrospective path.
The adapter emits no `completed_at`, `available_at` or `information_cutoff_at` and
does not manufacture historical availability or final-result maturity.

## Identity verification and exclusions

An accepted row needs an unambiguous player, game and team mapping, all supplied
assertions for its lookup key verified, and its player owner explicitly unaffected.
The mapped team must be a participant in supplied historical game metadata; RAW
season/week/phase must match that metadata. This is source-team/game compatibility,
not independent proof of a full historical roster or participation.

A lookup key assigned to multiple owners taints every canonical owner in that
supplied connected alias component. All linked observations are excluded, even
when an individual alias has one verified mapping. Conflicting unverified mapping
assertions still expose conflicts. An explicit unaffected=False likewise quarantines
the whole affected player-owner component. Legitimate multiple identifiers pointing
to one person remain valid across games. No mappings are attached, selected among
conflicting owners or changed.

Canonical `(game_id, player_id)` collisions fail the entire call, before team,
phase or cohort exclusion can hide them. This guard includes unique unverified
candidate owners; their negative verification status cannot conceal a collision
that threatens a verified observation. Already conflicting/affected owner components
are quarantined. Exact duplicate mapping assertions are structural errors.

Other valid but ineligible observations are excluded once, retaining source
lineage, all seven statistics and one reason. Precedence follows the resolution
stages below; `definitions.EXCLUSION_REASONS` enumerates every reason:

1. ANONYMOUS_PLAYER.
2. Player mapping: missing, conflicting, affected, then unverified.
3. Game mapping: missing, conflicting, then unverified; missing game metadata next.
4. Team mapping: missing, conflicting, then unverified; out-of-range validity next.
5. Unsupported source phase; season/week/phase mismatch; team/game mismatch;
   finally compatible NONREGULAR_SEASON.

Source phase mappings are REG to regular, POST to postseason and PRE to preseason.
Other nonblank source types are retained as UNSUPPORTED_SOURCE_PHASE exclusions,
not reinterpreted as regular. Only compatible regular-season observations enter
the research cohort. Missing mappings are not invented, anonymous rows receive
no synthetic identity, and names never determine acceptance. Player team changes
between games remain valid and preserve prior team attribution.

Malformed required fields, invalid statistics/clocks/provenance, contradictory
snapshot membership and canonical collisions raise `ValueError` with no partial
report. Ordinary exclusions do not conceal those structural failures.

## Exact output and fingerprint contracts

Returns a dictionary with these keys (`definitions.REPORT_FIELDS`):

    research_contract_version, evaluation_class,
    accepted_observations, excluded_observations, counts, snapshots,
    mapping_provenance, mapping_inputs_fingerprint, snapshot_reconciled,
    upstream_coverage, identity_verification, research_fingerprint

`ACCEPTED_FIELDS` defines 35 fields: game/player/team IDs, season, phase, week,
UTC kickoff, seven statistics, the sixteen lineage fields below, three lists of
mapping evidence IDs, evaluation class and research contract version.
`EXCLUDED_FIELDS` defines 28 fields: the same lineage, RAW season/week, seven
statistics, exclusion_reason, evaluation class and research contract version.

The sixteen lineage fields are source_id, source_partition_season,
selected_ingestion_run_id, raw_player_stats_id, raw_ingestion_run_id,
source_record_hash, hash_validation, source_game_id, source_player_id, source_team,
source_season_type, source_first_observed_at, source_observed_at, raw_ingested_at,
mapping_snapshot_id, mapping_inputs_fingerprint. Accepted rows also preserve
sorted unique game_mapping_evidence_ids, player_mapping_evidence_ids and
team_mapping_evidence_ids. An exclusion does not assert a canonical identity.

Accepted rows sort by `(kickoff_at, game_id, player_id)`. Exclusions sort by
`(source_id, source_partition_season, selected_ingestion_run_id, raw_player_stats_id)`.
Snapshot summaries sort by source/partition and retain the normalized manifest,
supplied_rows, accepted_observations and excluded_observations.
Counts include selected_snapshots, input_observations, membership_rows,
accepted_observations, excluded_observations, all exclusions_by_reason and all
hash_validation_counts (including zero-valued categories). Every input observation
is accepted or excluded exactly once in a successful report.

The report sets snapshot_reconciled=True, upstream_coverage="NOT_CERTIFIED" and
identity_verification="CALLER_ASSERTED". A verification assertion and evidence
reference are not independent verification of identity facts.

`mapping_inputs_fingerprint` uses the repository's canonical JSON/SHA-256 utility
over normalized mapping provenance, all supplied normalized mapping assertions
and canonical game metadata. Lists are sorted canonically; the entire supplied
mapping scope, including unused assertions, participates because it can expose
cross-observation conflicts. The declared evidence_sha256 is a reference, not a
file checksum independently recomputed by this adapter.

`research_fingerprint` hashes the complete normalized report except its own hash
field using the same utility. This covers accepted/excluded projections and
lineage, selected snapshots, counts, verification modes and mapping provenance.
Input ordering and equivalent timezone offsets do not affect it. Relevant selected
statistics, payload hashes, observation clocks or mapping evidence changes do.
Unknown input metadata outside these projections is ignored. No current-time field
is generated, and no deterministic fingerprint certifies factual correctness.

## Remaining acquisition and research boundaries

Real use requires separately authorized acquisition of pinned successful snapshot
exports and membership evidence, original payloads where verification is desired,
verified stable mappings with an explicit unaffected scope, validity-aware team
mappings, historical game metadata and retained mapping evidence. This milestone
performs no operational database exports or data acquisition.

Accepted subsets are not PP-03 publication or activation. Source-row cohorts do
not represent all active/eligible players; absent player-game rows are not zero
labels. Historical source availability, actual completion and final-label readiness
remain separate requirements. Synthetic fixtures establish contract/calculation
behavior, not real-data readiness. DR-09 owns retrospective windows, feature-label
joins and chronological dataset splits; none is implemented here. MEM-02 and the
original checkout remain outside scope.

Focused checks from the PlayerAnalytics clone's dedicated `.venv`:

    python -m pytest -q tests/research/player_observations
    python -m pytest -q tests/ingestion/nflverse/test_player_stats_contract.py tests/ingestion/nflverse/test_player_stats_repository.py tests/ingestion/nflverse/test_player_stats_ingestion.py tests/features/player_game_usage
    python -m ruff check src/nfl_quant/research tests/research/player_observations
    python -m ruff format --check src/nfl_quant/research tests/research/player_observations
    git diff --check
