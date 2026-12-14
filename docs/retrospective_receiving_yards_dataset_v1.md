# DR-09 — Retrospective Receiving-Yards Dataset V1

Dataset version: `retrospective_receiving_yards_dataset_v1`.
Evaluation class: **RETROSPECTIVE_RESEARCH**.

This pure builder creates chronological rolling features and receiving-yards labels
from the selected, mapped source-row population of an accepted DR-08 report. It
performs no IO, identity resolution, operational execution, materialization or model
execution. DR-08 and PA-01 through PA-05 remain unchanged.

## Exact public inputs

Import `build_retrospective_receiving_yards_dataset` from
`nfl_quant.research.receiving_yards_dataset.builder`. All three arguments are
keyword-only:

```python
build_retrospective_receiving_yards_dataset(
    research_report=report,
    maturity_evidence=evidence,
    split_configuration={
        "training_end_at": training_end,
        "validation_end_at": validation_end,
    },
)
```

`research_report` is the DR-08 mapping with exactly its 12 `REPORT_FIELDS`, including
35-field accepted and 28-field excluded observation mappings. Its collection fields
are lists. Schema field sets must match exactly; mapping insertion order is immaterial.
The builder checks version/class, literal True snapshot reconciliation, NOT_CERTIFIED
coverage and CALLER_ASSERTED identity status, the complete parent fingerprint,
statistics, lineage, mapping provenance references and source clocks. It reconciles
all top-level count categories and nested exclusion/hash-mode counts, all snapshot
counts, snapshot/run membership references, RAW ID/hash/source-grain uniqueness and
run source ownership. Accepted rows must be identified regular-season observations,
unique at `(game_id, player_id)`, with consistent season, phase, week and UTC kickoff
for each game. Evidence-ID lists must be nonempty, sorted, unique nonblank strings.

The accepted DR-08 schemas are imported rather than replaced. All seven statistics
retain PP-02 signed 32-bit yardage and nonnegative 32-bit counts, strict integer and
boolean rejection. PA-01 supplies validated per-game usage calculations. Anonymous
and otherwise excluded DR-08 rows are validated and counted but never enter history
or labels. Source observation clocks remain observation clocks, even when they occur
years after the game. The builder does not receive original RAW payloads or original
mapping assertions and cannot repeat their independent verification. Parent hash
verification proves consistency of the supplied report, not source authenticity,
identity truth or independent completeness.

`maturity_evidence` is an iterable of mappings with exactly `MATURITY_FIELDS`:

| Field | Contract |
| --- | --- |
| game_id | Positive canonical integer in [1, 2^63 - 1], present among accepted observations |
| parent_research_fingerprint | Exact supplied DR-08 research fingerprint, lowercase SHA-256 |
| is_final | Genuine Python boolean asserting final game status |
| statistics_final | Genuine Python boolean asserting the selected statistics are suitable final research observations |
| evidence_reference | Nonblank reference retained exactly |

One assertion per game covers **all selected accepted observations for that game
within that exact report fingerprint**. A changed parent requires newly bound
assertions; an assertion for a different report or unknown game is invalid. A generic
final-game assertion alone is insufficient: statistics_final must also be positive.
No completion or availability timestamp is asserted or inferred. These are
caller-supplied maturity assertions, not independently certified facts.

Repeated assertions, including identical duplicates, fail validation rather than
being deduplicated or arbitrarily selected. Missing evidence excludes the game's
accepted observations with MISSING_MATURITY_EVIDENCE. A false is_final excludes with
GAME_NOT_FINAL; otherwise false statistics_final excludes with STATISTICS_NOT_FINAL.
That is also the precedence when both assertions are negative. Only positive,
covered observations may become labels or historical observations. Invalid reports,
malformed evidence and contradictory inputs raise ValueError without a partial result.

`split_configuration` is a mapping with exactly `training_end_at` and
`validation_end_at`, both timezone-aware datetime objects representable in UTC.
Normalize them to UTC and require training_end_at < validation_end_at. No seasons
are hardcoded.

## Cohort and historical populations

Every maturity-eligible accepted player-game becomes one dataset row, including
observed zero/negative receiving yards, no target receiving opportunities and empty
history. No filter uses target production, position, volume or efficiency. Missing
player-game observations are never fabricated. This remains a selected source-row
cohort, not all active, rostered or eligible NFL players, and not canonical PP-03
publication or activation.

For each target, history contains only maturity-eligible regular-season observations
for the same canonical player and season, a different game identity and kickoff
strictly earlier than target kickoff. Sort observations by `(kickoff_at, game_id)`;
equal-kickoff games never contribute to each other. Same-season team changes preserve
prior-game team attribution and do not reset player history.

L3 is the latest three eligible observations, L5 the latest five, and season all
eligible prior observations. Missing or maturity-excluded observations are not zeros
and do not consume a window slot. No ingestion/observation clock is used as an
availability filter. This is **kickoff-order retrospective selection with selected
final/current-revision statistics**. It does not reconstruct what was known at a
historical prediction instant, and earlier kickoff does not prove earlier completion.

## Mathematics and explicit model-input allowlist

PA-01 `calculate_player_game_usage` supplies opportunities = targets + carries,
touches = receptions + carries, scrimmage_yards = receiving_yards + rushing_yards,
and scrimmage_touchdowns = receiving_tds + rushing_tds. DR-09 imports public PA-02
window and mathematical definitions; it neither imports private aggregation helpers
nor invokes PA-02's strict selector using manufactured timestamps.

For each window, the eleven `avg_` metrics are arithmetic sums divided by observed
game count, using these PA-02 variables in order:

    targets, receptions, carries, opportunities, touches, receiving_yards,
    rushing_yards, scrimmage_yards, receiving_tds, rushing_tds,
    scrimmage_touchdowns

The five ratios divide sums across that same window, rather than averaging per-game
ratios:

| Metric | Sum numerator / sum denominator |
| --- | --- |
| catch_rate | receptions / targets |
| yards_per_target | receiving_yards / targets |
| yards_per_reception | receiving_yards / receptions |
| yards_per_carry | rushing_yards / carries |
| yards_per_touch | scrimmage_yards / touches |

`MODEL_INPUT_FIELDS` is the explicit ordered 51-field allowlist. For each window
in order `l3`, `l5`, `season`, emit `<window>_games`, the eleven
`<window>_avg_<variable>` fields in the order above, then the five
`<window>_<ratio>` fields in table order. This is 48 analytical features and three
coverage features, all defined in definitions.py. No label, identity, timestamp,
source lineage, evidence reference, split or target-game production is a model input.

Empty windows have count zero and None for every analytical metric. A zero summed
denominator produces None; observed zeros still contribute coverage. Signed yardage,
lateral production, negative yardage ratios and source-permitted catch rates above
one are retained. No clipping, imputation, scaling, rounding or feature selection
occurs. Arithmetic follows the existing PA-02 Python integer-sum/float-division
conventions; counts remain integers.

The only label is `label_receiving_yards`, exactly the validated signed receiving_yards
value of that target. Other target production fields are not copied to dataset rows.

## Temporal partitions and sequential evaluation

- TRAIN: target kickoff < training_end_at.
- VALIDATION: training_end_at <= target kickoff < validation_end_at.
- TEST: target kickoff >= validation_end_at.

All players from a canonical game share its validated kickoff and therefore its
partition. Empty partitions are explicitly reported with zero counts; their presence
is not a claim of training readiness. Output sorts by target kickoff, game ID and
player ID.

Under this retrospective sequential-evaluation protocol, earlier validation/test
games can supply historical observations for later targets. This does not permit
fitting models, preprocessing or hyperparameters on held-out data outside their
assigned roles. No such fitting occurs here.

## Exact output schemas

`REPORT_FIELDS` defines the 15-field dictionary:

    dataset_version, evaluation_class, parent_research_fingerprint,
    model_input_fields, label_field, split_configuration, rows,
    maturity_exclusions, maturity_evidence, counts, history_coverage,
    upstream_coverage, identity_verification, maturity_verification,
    dataset_fingerprint

`ROW_FIELDS` defines 83 collision-free fields, ordered as:

- game_id, player_id, team_id, season, season_phase, week, target_kickoff_at,
  partition, evaluation_class, dataset_version;
- the sixteen DR-08 LINEAGE_FIELDS: source_id, source_partition_season,
  selected_ingestion_run_id, raw_player_stats_id, raw_ingestion_run_id,
  source_record_hash, hash_validation, source_game_id, source_player_id, source_team,
  source_season_type, source_first_observed_at, source_observed_at, raw_ingested_at,
  mapping_snapshot_id, mapping_inputs_fingerprint;
- game_mapping_evidence_ids, player_mapping_evidence_ids,
  team_mapping_evidence_ids, target_maturity_evidence_reference;
- the 51 MODEL_INPUT_FIELDS, label_receiving_yards, history_lineage.

`history_lineage` maps l3/l5/season to chronological lists with exactly the 21
OBSERVATION_REFERENCE_FIELDS: game_id, player_id, team_id, kickoff_at, the sixteen
DR-08 lineage fields and maturity_evidence_reference. These identify the exact
contributing accepted observations within the parent report, including historical
teams and RAW versions. They are metadata, not predictive features. Maturity
exclusions use those same 21 fields plus exclusion_reason (22 fields); the evidence
reference is None when evidence is missing. Exclusions sort by kickoff/game/player,
as do eligible dataset rows. No artificial completed_at, available_at or
information_cutoff_at appears in any output.

`maturity_evidence` retains all supplied validated positive and negative assertions,
sorted by game ID. `split_configuration` retains normalized UTC boundaries.

`counts` has the twelve COUNT_FIELDS: accepted_dr08_observations,
dr08_excluded_observations, maturity_eligible_observations,
maturity_excluded_observations, dataset_rows, unique_players, unique_games,
rows_by_season, rows_by_partition, exclusions_by_reason, observed_zero_label_count,
negative_label_count. rows_by_season uses sorted string season keys, including zeros
for accepted seasons entirely excluded by maturity. Partition and exclusion maps
always include all defined categories. DR-08 exclusions are reported separately and
are not counted as DR-09 maturity exclusions.

Reconciliation is accepted_dr08_observations = maturity_eligible_observations +
maturity_excluded_observations, and dataset_rows = maturity_eligible_observations.

`history_coverage` has five HISTORY_COVERAGE_FIELDS: cold_start_rows,
rows_with_1_2_prior, rows_with_3_4_prior, rows_with_at_least_5_prior and
undefined_feature_counts. Coverage buckets use season_games and sum to dataset_rows;
undefined_feature_counts reports None counts for each of the 48 analytical fields.
The three count features are always defined. All values and nested collections are
fresh outputs; supplied inputs are not modified.

## Fingerprints and evidence boundaries

The complete DR-08 research fingerprint is retained as parent_research_fingerprint.
Its complete normalized report content is verified using the existing canonical
JSON/SHA-256 utility, excluding only its own fingerprint field. DR-08's canonical
report population order is part of that parent fingerprint.

The dataset fingerprint uses the same utility over the complete output except its
own fingerprint. It incorporates parent scope, version/class, model-input schema,
label contract, UTC split configuration, normalized maturity assertions, rows,
labels, per-window history lineage, exclusions and coverage. Equivalent evidence
input order and split timezone offsets produce identical outputs and fingerprints.
Relevant parent data, labels, lineage, evidence or split changes change fingerprints.
A fingerprint provides content consistency, not a certificate of source truth.

## Worked synthetic example

A player's three earlier mature same-season games have:

| Game | Targets | Receptions | Receiving yards | Carries | Rushing yards | Receiving TDs | Rushing TDs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 1 | 10 | 1 | 5 | 1 | 0 |
| 2 | 4 | 3 | 30 | 2 | 6 | 0 | 1 |
| 3 | 0 | 0 | 7 | 1 | -2 | 1 | 0 |

For game 4, all windows have three observed games. Average targets = 2,
receptions = 4/3, carries = 4/3, opportunities = 10/3, touches = 8/3,
receiving yards = 47/3, rushing yards = 3, scrimmage yards = 56/3,
receiving TDs = 2/3, rushing TDs = 1/3 and scrimmage TDs = 1.
Catch rate = 4/6; yards per target = 47/6; per reception = 47/4;
per carry = 9/4; per touch = 56/8 = 7. Lateral production in game 3 remains valid.
A zero-yard game-4 label remains a row and changes none of these historical values.
Game 1 itself is a cold start with three zero coverage counts and 48 None metrics.

Synthetic tests also compare all 51 values against PA-02 using fixtures with their
own genuine synthetic completion/availability timestamps. Those fixture facts are
only mathematical regression inputs; DR-09 production never fabricates such clocks.

## Remaining DR-10 dependencies

Real dataset acquisition, authorized exports/materialization, source/identity
certification and evidence acquisition for each selected final statistical version
remain unresolved. Caller-owned maturity assertions need reviewed real evidence;
synthetic validation does not establish real-data readiness or predictive performance.
This retrospective chronological research does not establish strict historical PIT
correctness and is not prospective prediction/evaluation. Actual completion clocks,
historical statistical revisions and source availability remain separate requirements.
There is no operational database access, persistence infrastructure, training,
publication, PA-03 expansion, PA-04/05 integration or MEM-02 work in DR-09.

Focused validation uses the PlayerAnalytics clone's dedicated Python:

    python -m pytest -q tests/research/receiving_yards_dataset
    python -m pytest -q --import-mode=importlib tests/research/player_observations tests/features/player_game_usage tests/features/player_pregame_rolling tests/ingestion/test_hashing.py
    python -m ruff check src/nfl_quant/research/receiving_yards_dataset tests/research/receiving_yards_dataset
    python -m ruff format --check src/nfl_quant/research/receiving_yards_dataset tests/research/receiving_yards_dataset
    git diff --check

New untracked files also require individual no-index whitespace checks, since git
diff --check alone does not include them.

Use importlib mode when combining the retained suites: PA-01 and PA-02 both have
a test_calculator.py module, which otherwise collides under default collection.
