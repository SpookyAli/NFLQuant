# Weekly Champion Runner V1

## Purpose and frozen identities

`spread_home_margin_weekly_champion_runner_v1` implements the manual
[Weekly Champion Operations V1](spread_home_margin_weekly_champion_operations_v1.md)
runbook. The manual runbook remains the canonical conceptual operational policy;
this runner is its executable implementation.

| Contract | Identity |
| --- | --- |
| Champion | `spread_home_margin_champion_v1` |
| Active model | `spread_home_margin_ridge_elo_v1` |
| Explicit rollback | `spread_home_margin_ridge_v1` |
| Readiness | `spread_home_margin_champion_readiness_v1` |
| Matrix | `game_matrix_v1` |
| Historical Elo | `team_game_elo_context_v1` |
| Prospective Elo | `team_game_elo_prospective_v1` |

The runner version is operational, not a new prediction model. Frozen algorithms,
features, cutoff/training populations, activation, and readiness semantics remain
unchanged.

## Commands and repository prerequisites

From the repository root with the project Python environment active:

```powershell
python scripts\modeling\run_spread_home_margin_weekly_champion.py `
    --season 2026 `
    --week 5
```

Default is **prepare only**: refresh and validate through readiness, produce
operational evidence, and stop before inference. Successful preparation prints
`STRUCTURALLY READY — DO NOT FINAL-PUBLISH YET`. It produces no model artifacts
or predictions, although the existing publishers refresh upstream database data.

To request publication:

```powershell
python scripts\modeling\run_spread_home_margin_weekly_champion.py `
    --season 2026 `
    --week 5 `
    --publish
```

Only `--season`, `--week`, `--publish`, and optional `--evidence-dir` are accepted.
Abbreviations, model/version selection, tuning, skip/force flags, and confirmation
bypasses are unavailable.

Before ingestion or any database write, the runner checks branch `main`, a clean
working tree including untracked files, and equal local `main`/`origin/main`
revisions. It records branch, commit, origin/main commit, and cleanliness. Only
read-only Git branch, rev-parse, and status calls use subprocess. The runner does
not fetch, pull, switch branches, reset, clean, stash, or modify Git state. Operators
must establish the repository prerequisites separately. A feature-branch invocation
fails before ingestion. Tests inject/mock the repository-state provider.

## Architecture and phase order

The thin CLI creates one engine, passes it to the operations library, and disposes
it exactly once in `finally`. Each existing publisher/validator retains its own
connections and transactions; no encompassing weekly transaction is created.
Internal NFLQuant operations are direct Python API calls, never subprocess scripts.

`operations.spread_home_margin_weekly` owns phase order, gates, confirmation, and
structured results. `operations.weekly_support` owns read-only Git inspection,
file verification, SHA256, and atomic JSON evidence. Neither implements model
inference or feature algorithms.

Every invocation, including `--publish`, starts from the beginning:

1. Repository prerequisite gate.
2. Schedule ingestion; canonical Core game/result publication.
3. Read arithmetic prior-week Core status evidence, where applicable.
4. PBP ingestion; PBP coverage validation.
5. Canonical play events; completed-game team PBP features.
6. Pregame PBP publication; independent SQL validation.
7. Matrix V1 publication; existing Matrix validation.
8. Historical Elo publication; existing historical validation.
9. Prospective Elo publication; existing prospective validation.
10. Champion Readiness V1.
11. For publish mode, explicit human checkpoint.
12. Champion V1; output verification; SHA256 provenance; evidence log.

A previous preparation evidence file is never a resume token. Publish reruns all
refreshes and gates so its human decision follows a newly prepared snapshot.

## Reusable validation APIs

PBP coverage logic and SQL now live solely in
`nfl_quant.diagnostics.pbp_game_coverage.validate_pbp_game_coverage`. Its immutable
report retains counts and issue IDs. Fail criteria remain the sum of unresolved
raw source game IDs, final Core games without NFLverse external IDs, final Core
games missing raw PBP, and structural integer issues. Non-final games with PBP
remain diagnostic and do not contribute violations. The existing
`scripts/diagnostics/check_pbp_game_coverage.py` delegates to that API and retains
its output and exit behavior.

Pregame validation lives in
`nfl_quant.features.team_game_pregame_pbp.validation.validate_pregame_pbp`. The
unchanged independent SQL moved from the scripts directory to packaged
`validation.sql`. Its immutable aggregate contains per-season feature row counts,
max updated_at, and full violation details. The existing
`scripts/features/validate_team_game_pregame_pbp_features.py` delegates to the API
and retains its output and exit behavior. Both extracted validators use REPEATABLE
READ with `SET TRANSACTION READ ONLY` and do not dispose the caller-owned engine.

The weekly Matrix report wraps existing `load_matrix_sources`, `load_stored_matrix`,
and `validate_matrix` in a read-only REPEATABLE READ snapshot. It requires zero
violations and equal target/Matrix row counts. Elo uses existing
`validate_elo_context` and `validate_elo_prospective`; both require zero violations
and equal actual/expected team rows. Readiness must report ready and zero violations.

## Structural readiness and the human publication checkpoint

Champion Readiness PASS proves structural compatibility only. It does not prove
the prior-week publication policy. The operator must intentionally establish that
prior-week games which should inform final publication are complete and incorporated
through the refreshed sources/features/Matrix/Elo. Counts are not an automatic
completion decision.

After canonical Core publication, a read-only diagnostic counts arithmetic
`target_week - 1` total/final/scheduled/other-status games. Counts may differ with
byes or schedule changes. For Week 1 and similar boundary requests, the report
states that no simple arithmetic prior-week policy can be inferred. The human
checkpoint remains required. No `prior_week_complete = true` is inferred.

In publish mode, after readiness succeeds, the runner displays preparation and
prior-week evidence, explains the distinction, and prompts:

```text
Type FINAL PUBLICATION READY to continue:
```

Only the exact, case-sensitive raw response `FINAL PUBLICATION READY` authorizes
champion execution. Whitespace is not stripped. Wrong case, extra whitespace,
empty input, EOF, or interruption at this prompt records
`PUBLICATION_NOT_AUTHORIZED`, exits 2, and executes neither champion nor rollback.
The library accepts an injected confirmation callback; it does not call input
itself. The CLI supplies input. Prepare mode never prompts.

## Champion output verification and provenance

The existing champion remains the sole owner of model outputs. The runner uses
its returned manifest/predictions/artifact paths; it does not invent alternate
model paths or deserialize the joblib binary.

Both the returned manifest and generated JSON must match frozen active/Matrix/Elo
identities, requested season/week, readiness scheduled-target count, training-game
count, and cutoff. Counts/IDs must be genuine positive integers. Cutoffs are
normalized as timezone-aware UTC instants before comparison. Manifest target IDs
must be unique, have the declared length, and agree between returned/file metadata.

CSV checks require exact row count, unique game IDs, the same ordered IDs as the
manifest, and finite numeric margins. Missing files or any mismatch invalidate
publication. SHA256 is streamed over all three files and recorded in uppercase.
The artifact is only checked for file existence and hashed; its binary is not
loaded. Output files remain under the active model's existing paths.

Readiness and champion use separate snapshots. A detected count/cutoff/identity
mismatch fails closed; these checks do not provide a transaction spanning the
entire operation. Coordinate upstream writers as described in the manual runbook.

## Evidence schema and storage

Default root:

```text
outputs/operations/spread_home_margin_weekly_champion_v1/
    season_<season>_week_<week:02d>/
        <UTC timestamp>_<unique run ID>_prepare.json
        <UTC timestamp>_<unique run ID>_publish.json
```

`--evidence-dir` changes only this operational evidence root. Each run receives a
new file; it never resumes or overwrites a prior preparation record. Records are
UTF-8, indented with sorted keys and `allow_nan=False`, written to a temporary
file in the same directory, flushed/fsynced, then atomically replaced into their
unique destination. Temporary files are cleaned on controlled write errors.

Stable top-level fields include:

- Runner version, UTC start/completion timestamps, mode, season, target/prior week.
- Repository state; ordered phase names, PASS/FAILED status, and structured results.
- Prior-week diagnostic state, readiness counts/cutoff/coverage/violations.
- Publication requested/authorized flags; champion contract/model identities and
  training/target rows when executed.
- Output-verification paths and count; manifest/predictions/artifact SHA256 hashes.
- `rollback_used: false`, final status, and error stage/message when applicable.

Publisher counts and validator results are captured in their phase entries,
including pregame per-season timestamps/details and full readiness actual/expected
coverage. Raw model objects are never serialized. No DSNs, credentials, environment
variables, or exception traceback content are recorded. External failures record
the stage and exception type rather than potentially sensitive exception text.
Controlled gate failures and denied publication also receive best-effort evidence.
An evidence-write failure is reported explicitly with exit 1; valid champion outputs
are preserved and must be investigated before treating publication as complete.

## Stop conditions and statuses

| Outcome | Frozen status | Exit |
| --- | --- | --- |
| Full preparation through readiness succeeds | `PREPARE_PASS` | 0 |
| Authorized champion and verification succeed, evidence written | `PUBLICATION_PASS` | 0 |
| Operator does not provide exact confirmation | `PUBLICATION_NOT_AUTHORIZED` | 2 |
| Repository, producer, gate, champion, verification, or evidence failure | `FAILED` | 1 |

Each failure stops downstream execution. PBP failure stops before play events;
pregame failure stops before Matrix; Matrix failure stops before Elo; historical
Elo failure stops before prospective Elo; prospective failure stops before
readiness; readiness failure stops before prompting. Champion exceptions and
invalid files stop publication. Evidence writing is still attempted for controlled
failures; its successful path is printed at the end. Earlier successful publishers
may already have committed; investigate and rerun the complete workflow after repair.

Rollback is a separate operator incident action using the existing rollback CLI.
This runner never invokes it automatically or exposes a rollback flag. It does
not change models, tune parameters, rerun historical OOF experiments, persist
predictions to PostgreSQL, or create a migration.

## Already observed Week 5 reference

The manual runbook was executed successfully for 2026 Week 5 before this runner
was implemented. Supplied evidence: 64 Core final and 208 scheduled games; final
PBP coverage 64/64 PASS; 544 pregame rows and zero violations; 272 Matrix rows
(64 labeled, 208 unlabeled), zero violations; historical Elo 128/128 rows for 64
games and prospective Elo 416/416 rows for 208 games, both clean. Week 5 readiness
used cutoff `2026-10-09T00:15:00+00:00`, 15 canonical/Matrix games and scheduled
targets, 2291 training games, historical Elo 4582/4582 and prospective Elo 30/30,
zero violations. Champion used 2291 training rows and produced 15 predictions.

Previously frozen provenance, not newly recomputed evidence:

```text
manifest
D355F86F1638785669004D7259F55DF2B266D9F4D5AAC3C870A41F2585F8F502
predictions
CF95E9B15EE9F5BB961E738944672D886493AA231E28A5D7F5ED742F6BF75F65
artifact
26A656EEEFD987B7C5F1659A383EEC5F5A328C0219FCF14E6C234098B3B2CD3A
```

These counts/hashes are not universal future expectations. Implementation uses
synthetic tests only; no live weekly refresh, champion execution, or new production
prediction is part of this milestone's implementation.
