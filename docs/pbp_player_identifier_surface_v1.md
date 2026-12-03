# NFLverse PBP player identifier surface V1

Contract: `nflverse_pbp_player_identifier_surface_v1`.

Implementation only; read-only inspection of existing immutable RAW payloads.
No ingestion, source refresh, player attribution publishing, feature engineering,
modeling, identity creation or remediation is implemented. This is a GSIS reference
surface, not an ESPN crosswalk and not evidence of complete player participation,
official statistical totals, individual coverage matchups or pregame availability.

## Sources and reviewed boundary

The explicit registry below follows the supplied CP3.3b.6.2A historical audit and
the approved task registry, inspected alongside migration 0007 and the existing
PBP adapter. Official references are the [nflreadr PBP dictionary](https://nflreadr.nflverse.com/articles/dictionary_pbp.html)
and [nflfastR decode_player_ids](https://nflfastr.com/reference/decode_player_ids.html).
The latter documents decoded player-ID columns and additional derived ID fields.
It does not authorize discovering new identity surfaces by unrestricted suffix
matching. The adapter, required columns, RAW projections and source hashes are
unchanged. No new migration is needed.

The supported namespace is GSIS. No ESPN identifier field has been established
by this audit. Name/team/position fields are descriptive. Numeric values are not
coerced into GSIS or ESPN identifiers. Coverage is confined to registered
top-level fields in stored PBP versions, not arbitrary nested JSON or all future
NFLverse schemas.

## Exact field registry

The contract registers **42 event fields**:

| Group | Fields |
| --- | --- |
| Offense | passer_player_id, receiver_player_id, rusher_player_id, lateral_receiver_player_id, lateral_rusher_player_id |
| Defense | solo_tackle_1_player_id, solo_tackle_2_player_id, assist_tackle_1_player_id, assist_tackle_2_player_id, assist_tackle_3_player_id, assist_tackle_4_player_id, tackle_with_assist_1_player_id, tackle_with_assist_2_player_id, tackle_for_loss_1_player_id, tackle_for_loss_2_player_id, qb_hit_1_player_id, qb_hit_2_player_id, sack_player_id, half_sack_1_player_id, half_sack_2_player_id, pass_defense_1_player_id, pass_defense_2_player_id, interception_player_id, lateral_interception_player_id, lateral_sack_player_id, safety_player_id |
| Special teams | kicker_player_id, punter_player_id, kickoff_returner_player_id, punt_returner_player_id, lateral_kickoff_returner_player_id, lateral_punt_returner_player_id, own_kickoff_recovery_player_id, blocked_player_id |
| Turnovers/other | forced_fumble_player_1_player_id, forced_fumble_player_2_player_id, fumbled_1_player_id, fumbled_2_player_id, fumble_recovery_1_player_id, fumble_recovery_2_player_id, td_player_id, penalty_player_id |

The **six derived fields** are passer_id, receiver_id, rusher_id, fantasy_id,
fantasy_player_id and id. They are GSIS investigation references, not extra
statistical events. They need not equal the corresponding event-field values.
The registered all-null lateral_sack_player_id surface remains inspected.

Reviewed non-player exclusions: game_id, old_game_id, play_id,
drive_play_id_started, drive_play_id_ended, stadium_id and nfl_api_id.
Unknown player/GSIS/ESPN-like keys or other ID-suffixed names are drift diagnostics,
not automatic registry extensions. Detection is case-insensitive; authorization
still requires an exact registered field name. Name/team/position suffixes are
descriptive exclusions. Arbitrary non-identity names are inventoried but are not
interpreted as mappings. No claim is made that naming heuristics detect every
possible identity-bearing field.

## Value and coverage semantics

Each registered field separately records MISSING, NULL, EMPTY, STANDARD_GSIS,
LEGACY_OR_NONSTANDARD_IDENTIFIER, INVALID_TYPE or UNSUPPORTED_COMPLEX_VALUE.
Exact strings retain leading zeros, whitespace and legacy spelling. No trimming,
delimiter splitting, numeric coercion or name inference occurs. Existing
investigated legacy strings may match exactly and are reported as nonstandard;
unexpected nonstandard strings outside the investigation scope block coverage.
Null values create no reference. Missing fields and empty strings remain distinct
from source null and block complete coverage. Arrays/objects, numeric/Boolean
identity values, non-object payloads and unknown potential identifier keys block
coverage. Nested arrays/objects in any top-level field remain an unsupported
structure rather than an implied nested identity contract.

Complete top-level key names, per-field state counts, applicable seasons,
exclusions and drift names are reported without exporting full payloads.
Every explicitly requested season must have stored PBP coverage. An empty or
failed query cannot establish coverage for a requested season. UNKNOWN results
include explicit diagnostics; aggregate counters are labeled counts_complete=false
and may be partial, while matching_rows/eligible_evidence_rows are null. They are
never asserted as verified zero counts.

## Query and counting contract

The remediation reader scans all stored versions for the selected source, across
its available seasons. It does not select the latest row per play. The actual
required columns are raw_pbp_id, source_id, ingestion_run_id, source_game_id,
source_play_id, season, week, observed_at, source_record_hash and raw_payload.
Keyset batches use raw_pbp_id ordering and a bound source ID/field registry.
One lateral JSON inspection projects registered scalar values, top-level key
names and complex-value markers. Complex identity values are represented only by
their array/object type marker; no full complex payload is exported. This avoids
48 independent scans and arbitrary JSON substring searches. Exact Python string
equality on these exact JSON field projections identifies matching references.

Limits are 2,000 RAW versions per batch, 500,000 inspected versions and 20,000
matching field references. Statement/lock timeouts and the enclosing verified
REPEATABLE READ / READ ONLY transaction remain in force. Failure or limit
exhaustion returns UNKNOWN with incomplete counts, never successful truncation.
These implementation limits are not historical database totals.

Counters distinguish:

- matching_field_occurrences: each matching field in each RAW version;
- matching_event_field_occurrences versus matching_derived_field_occurrences;
- matching_raw_versions: unique matching raw_pbp_id values;
- matching_distinct_plays: unique source_game_id/source_play_id pairs;
- raw_versions_inspected, eligible_run_versions and noneligible_run_versions
  across all inspected versions, including those without matching identifiers;
- matching_eligible_raw_versions and matching_noneligible_raw_versions, each
  counting distinct matching RAW-version IDs rather than field occurrences;
- matching_eligible_field_occurrences and matching_noneligible_field_occurrences.

For complete inspection, eligible_evidence_rows equals
matching_eligible_raw_versions. Eligible unrelated versions do not contribute.
The global inspected population equals eligible_run_versions plus
noneligible_run_versions; matching_raw_versions equals the two matching-version
populations combined, and matching_field_occurrences equals the two matching
field-occurrence populations combined. Matching versions are subsets of their
respective global inspected populations. UNKNOWN inspection retains explicitly
partial counters (counts_complete=false), with matching_rows and
eligible_evidence_rows null.

Several fields can match in one version, and several versions can describe one
play. Neither is an extra distinct play or statistical event. Run eligibility
requires matching source ownership, dataset_name=pbp, succeeded status, non-null
start/finish clocks and finish >= start. Missing or nonqualifying runs are
noneligible. Noneligible versions remain separately counted diagnostic evidence,
not trusted ownership evidence. This is **not** full per-record hash verification.

Each matching reference retains raw_pbp_id, original source_record_hash,
ingestion_run_id, source_game_id, source_play_id, observed_at, field_name,
identifier_namespace, exact identifier_value, event/derived category and
run_eligible, the Boolean result of the verified run-eligibility predicate. Canonical
hashes of deterministically ordered references distinguish changed matching
evidence even when aggregate counts remain equal, including an eligibility swap
between two matching versions. The parent dependency and
discovery fingerprints cover coverage, counts and references. No global source
hashing definition or historical synchronization fingerprint is changed.

## Historical audit reference and limitations

The **supplied** CP3.3b.6.2A audit reported source 1, seasons 2018–2026:
408,647 RAW versions, 408,096 distinct plays, 2,334 games and 551 additional
versions; zero non-object payloads; all 408,647 versions run-eligible. It examined
100 identifier-related fields, found 47 fields with standard GSIS values and one
registered all-null field. Pending identities had 70 field occurrences (41 event,
29 derived); investigated historical GSIS had zero occurrences and investigated
ESPN text had zero matches. Keys in that inspected population were present in
every payload; no complex or delimiter-containing values were observed there.
These are supplied historical references, not constants or independently rerun
results. They establish neither exhaustive nested coverage nor future schema
compatibility. No historical dataset or operational artifact was refreshed.
The previous 40 event / 30 derived split was a manual consolidation discrepancy;
this documentation correction does not change historical artifacts or RAW data.

SQL-boundary and PostgreSQL-dialect tests cover registry/value semantics,
version/play counts, noneligible runs, schema drift, failures, resource bounds and
same-count provenance changes. Real PostgreSQL integration: **NOT EXECUTED**;
no separately authorized disposable environment was available. Operational
historical discovery was not executed. Provider authenticity, canonical ownership
correctness and temporal/statistical attribution require separate evidence and
contracts. No operational candidate readiness is established by synthetic tests.

The original CP3.3b.6.2 offline gate passed 209 remediation tests, 104
synchronization tests, 189 NFLverse ingestion tests and 3,496 full-suite tests.
Final consistency-hardening validation is recorded in
[the discovery contract](player_identity_remediation_discovery_v1.md), in its
final contract consistency hardening section.
