# PA-08.1A — Retrospective receiving-yards baselines V1

Implementation and synthetic validation only. No actual DR-09 experiment,
predictive performance result, operational publication or strict historical PIT
certification is established here. PA-08.1B requires separate authorization.

Approved DR-10D configuration:
`d995d5bac6b84dbc406a9b0cb363e3f9e19be264dc3bd76b948a4f9a8a9bbbe0`.
The owner approval is preserved separately in the PA-08.1A research handoff,
with the exact request and policy/predecessor identities. The approved proposal
files remain unchanged.

## Responsibility and inputs

`nfl_quant.research.receiving_yards_baselines` implements the approved seven
families over the [DR-09](retrospective_receiving_yards_dataset_v1.md) dataset and
fingerprint-bound [DR-08](pinned_research_observations_v1.md) parent. It does not
replace their contracts, build new features/datasets, resolve identities, acquire
data or access a database. Existing PA modules and team models are unchanged.

`Data.from_reports(parent, dataset, scope=...)` validates complete semantic
fingerprints, exact schemas, source/maturity lineage, labels, every historical
contributor and analytical value, counts and chronological partitions. It owns
immutable snapshots; supplied mappings and nested collections are not mutated.
Use the factory, not direct construction. No predecessor builder is invoked.

REAL scope accepts only the approved fingerprints:

- Parent: `8793026a6f38f40e26f6fe8259da82f243e95c702183ec91f0fc923c122aaa6a`.
- Dataset: `67957d15444f9d3bf6ff56337c3dbfaf472ec48b9d7f393e0261cc80ccfc547d`.

SYNTHETIC scope accepts separately fingerprinted fixtures, with their own
chronological cutoffs, and rejects either approved real fingerprint. It is a
test isolation contract, not a security boundary against arbitrary Python
callers. Content hashes establish identity/consistency, not owner authorization
or source truth. Validation of the supplied parent/lineage does not reperform
the original RAW payload, mapping or snapshot evidence investigations.

## Frozen recipes

All 14 candidates are defined in `definitions.CANDIDATES`: B0–B4, four B5 alphas
(.10, .25, .50, .75), and five B6 alphas (1000, 100, 10, 1, .1) in tie order.

| Family | Recipe |
| --- | --- |
| B0 | Exactly zero, native at every history depth |
| B1 | MU_T: future mean of all Full Population TRAIN labels, native throughout |
| B2 | Stored season average of receiving yards; MU_T for zero history |
| B3 | Stored latest-three average, using partial history; MU_T for zero history |
| B4 | Stored latest-five average, using partial history; MU_T for zero history |
| B5 | Normalized observed-game exponential average; MU_T for zero history |
| B6 | Deterministic Ridge on noncold TRAIN; bypass to MU_T for zero history |

B5 consumes exact ordered `history_lineage.season` references and the bound
parent's signed receiving yards. For n earlier observations, weights are
`(1-alpha)**(n-i)` for i=1..n, divided by their sum. No week padding,
cross-season state, recursive initialization anchor or aggregate-only
approximation is used. Future, target, other-player/season or source-hash
mismatches fail closed. Same-season team changes retain historical attribution.

B6 uses `Ridge(fit_intercept=True, solver="svd", positive=False, tol=1e-4,
max_iter=None, copy_X=True, random_state=None)`, equal row weights and an
unpenalized intercept. Both labels and predictions remain signed and unclipped.
The full TRAIN mean is shared across cohorts; Ridge and preprocessing use only
TRAIN rows with at least one prior observation. Empty required fitting pools
fail closed rather than inventing parameters.

## Preprocessing and cohorts

Estimator projections must contain exactly the ordered 51 DR-09 fields.
There are 48 analytics and three counts. The immutable `Transform` stores
nonmissing fit counts, 48 medians, 51 means and 51 population standard deviations.
All-missing analytical fit columns explicitly fill with zero and keep an
original-null indicator. Constant numeric SD is one. Counts are never imputed.
All 48 indicators are present and unscaled, even if constant in TRAIN, giving
99 transformed columns without automatic dropping. Fit methods reject holdout
partitions. Transform application never updates fitted values.

Observed zero is a value; empty-window averages and zero-denominator ratios are
undefined. Invalid types, bool statistics, nonfinite values, unexpected estimator
fields and contradictory history counts are errors. Permitted None values are
imputed only in ephemeral Ridge inputs, with their indicators; source values
remain unchanged. Negative yards and source-permitted catch rates above one
are not clipped.

- A: every valid bound row.
- B: `season_games >= 1` and `season_avg_targets > 0` (defined average).
- C: `season_games >= 3` and `season_avg_targets >= 2` (defined average).

C is nested in B in A. Cold groups are 0, 1–2, 3–4 and 5+ prior observations.
Outcome/position fields never determine these predicates. Position annotations
are optional exact-keyed retrospective diagnostics, not eligible model inputs.

## Explicit phases and serialization

The public workflow is deliberately separated:

1. `models.fit_training(data)` fits TRAIN only and returns immutable `Fitted`.
2. `workflow.score_validation(data, fitted)` scores the 14 validation candidates.
3. `workflow.select_validation(data, fitted, scores)` locks selection on cohort
   B VALIDATION: unrounded MAE, RMSE, baseline ID, candidate order. Only complete
   finite support is eligible. No TRAIN/TEST selection is accepted.
4. `workflow.score_test(data, fitted, selection)` requires the valid same-data,
   same-fit lock. It evaluates B0–B4 and the validation-locked B5/B6 settings,
   preserving all seven reporting families and the overall winner. It never
   searches TEST, refits or updates transforms. A family without complete
   validation support blocks final scoring, with its unsupported coverage
   retained in the validation receipt.

These are API descriptions, not authorization to execute the real experiment.
There is no operational CLI or automatically executing module.

`Fitted.document()`/`Fitted.restore()`, `Scores.document()`/`Scores.restore()`
and `LockedSelection.serialized` provide canonical JSON content identities.
Fitted artifacts bind policy/parent/dataset, all model configurations, input
and transformed schemas, training population, fitted parameters, package code
hashes and Python/numpy/scipy/sklearn environment versions. Restore/scoring
reject different environments, schemas, populations or parameter identities.
No pickle/joblib code-bearing serialization is used. A lock is a reproducible
validation receipt, not a signature or independent approval certificate.

R1 artifact validation requires the lock's complete validation-score document,
its matching content identity, and the same policy/data/fit bindings. Before
TEST scoring, stored selection metrics are reconciled against those validation
records; this verifies prior evidence without refitting, predicting again on
validation or selecting on TEST. Locks predating that verified-evidence schema
are rejected. No real historical selection artifacts existed at this checkpoint.
Frozen state constructors reject mutable backing collections, and frozen model
configuration checks preserve JSON value types (booleans are not numeric aliases).
Evaluation helpers snapshot one-shot iterables before reuse so bootstrap point
estimates and intervals refer to the identical supplied population.

## Reporting and uncertainty

`evaluation.metrics` reports signed-yard MAE/RMSE, signed error
`prediction-actual`, observed/scored/player/game counts, native/fallback/
unsupported counts, reason counts and coverage. Missing predictions are explicit
unsupported records; empty slices have null metrics/coverage, not artificial
zero errors. Complete pregame-universe coverage remains unknown.

`diagnostic_slices` includes A/B/C, all history groups, raw positions/UNKNOWN,
season/week, retained-new/returning players and negative/zero/positive realized
labels. Label slices are diagnostic only. `comparison` recomputes both models
on identical supported player-game keys and also exposes their full coverage;
positive comparator-minus-candidate error difference means improvement.

`bootstrap` uses the approved 10,000 paired player/game pigeonhole replicates,
seed 42, sorted clusters, independent replacement draws and multiplicity-product
row weights. Both models share weights and neither is refitted. Percentile
intervals are approximate. Zero-weight draws are discarded/countable, capped
at 100,000 attempts. Sparse slices with fewer than two players or games have
unavailable intervals. Reduced explicit `BootstrapConfig(..., True)` is rejected
for REAL scope and is only for synthetic tests.

## Limitations and validation

This remains caller-asserted identity/maturity research over observed records,
not a complete roster/player-prop universe. Strict kickoff ordering does not
prove completion or historical statistical availability. Earlier held-out games
may inform later historical inputs under the approved sequential protocol;
fitted parameters do not update. TEST was descriptively inspected in DR-10C,
is not entirely unseen, and covers only 2026 weeks 1–7. No combined
TRAIN+VALIDATION refit is implemented.

Focused offline checks use the dedicated clone environment, with bytecode and
pytest cache writes disabled:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --import-mode=importlib tests/research/receiving_yards_baselines
.\.venv\Scripts\python.exe -B -m ruff check --no-cache .
.\.venv\Scripts\python.exe -B -m ruff format --no-cache --check src/nfl_quant/research/receiving_yards_baselines tests/research/receiving_yards_baselines
```

The separate implementation handoff records actual test counts, regression
invocation compatibility, excluded database-creating fixtures, source/environment
inventory, documentation impact and proposed PA-08.1B instructions. Synthetic
readiness is separate from independent review, owner acceptance of implementation
and authorization for a real experiment.

## F.R1 successor: contributor-count validation and artifact compatibility

The accepted PA-08.1B/PA-08.1C results used the exact source bytes later preserved
in historical commit `9c493cda74135d40151b6bfbc18f7323fb471449`. That commit, its fitted artifacts,
locked selection and measured results remain unchanged. The historical validator
could accept an inflated `season_games` value in a resealed synthetic report
when the capped L3/L5 counts and actual contributors remained unchanged.

The uncommitted F.R1 successor directly requires, for each window,
`row[f"{window}_games"] == len(chosen)` after deriving the exact expected
historical contributors. Mismatches raise `ValueError` before accepting a
report. Existing type, lineage, temporal and analytical checks remain in place;
valid empty, partial and full windows retain their original calculations.
Cohorts, features, schemas, DR-10D policy and candidate configurations are
unchanged. Successor `data.py` SHA-256:
`ac79585d791fa7980bbc8c21cd69ab1446d918b3ca884759bf8190430be2cbfc`.
The eventual additive corrective commit is pending review; this working-tree source is not the historical experiment
source or the published PR head.

Fitted artifacts bind the complete package runtime source identity. Therefore
the unchanged historical B6:1000 artifact is expected to reject restoration
under the successor code. Reproducing the accepted experiment requires the exact
historical commit, original dependency environment, original bound inputs and
unmodified fitted/selection artifacts. No source-hash rebinding, compatibility
bypass, artifact regeneration, refitting or historical scoring is introduced.

The prior F read-only audit found zero count discrepancies in the accepted REAL
population: 43,936 rows and 131,808 window counts. This correction does not
retroactively change the source that generated those results and establishes
no new predictive performance, strict historical PIT or production readiness.
New synthetic regression tests cover the counterexample, valid window boundaries,
internally consistent incorrect counts and strict source-identity rejection.
