# Weekly Champion Operations V1

Canonical manual, fail-closed procedure for publishing spread/home-margin
predictions for target Week N. This runbook separates source refresh, canonical
publication, feature refresh, validation, structural readiness, operational
publication readiness, champion execution, output/provenance verification, and
explicit rollback.

## Frozen supporting contracts

| Contract | Frozen identity |
| --- | --- |
| Champion | `spread_home_margin_champion_v1` |
| Active model | `spread_home_margin_ridge_elo_v1` |
| Rollback model | `spread_home_margin_ridge_v1` |
| Readiness | `spread_home_margin_champion_readiness_v1` |
| Matrix | `game_matrix_v1` |
| Historical Elo | `team_game_elo_context_v1` |
| Prospective Elo | `team_game_elo_prospective_v1` |

The [activation decision record](spread_home_margin_champion_activation_v1.md)
and [readiness contract](spread_home_margin_champion_readiness_v1.md) remain
frozen supporting contracts. This runbook adds manual publication-timing policy;
it changes neither contract.

## STRUCTURAL READINESS vs. FINAL PUBLICATION READINESS

Champion Readiness V1 PASS means the loaded Core/Matrix/Elo snapshot is internally
complete and compatible with the champion. It does **not** by itself mean all
prior-week results that should be incorporated before final weekly publication
are already reflected in that snapshot.

For final Week N publication, the operator must establish that Week N-1 is
complete enough to be intentionally incorporated. Normally, prior-week games
that should affect training are final in canonical Core, their NFLverse PBP is
available, PBP coverage passes, downstream PBP features have been refreshed,
pregame features rebuilt, Matrix V1 republished, historical and prospective Elo
replayed, and readiness passes after those refreshes.

Determine the intended prior-week game population from the current schedule and
canonical state. Do not assume a universal game count: bye weeks, postponements,
cancellations, and schedule changes can alter it. Record how any exception was
resolved. This policy does not relax strict kickoff cutoffs or supported statuses.
For season-opening or other boundary weeks, explicitly establish the applicable
prior-history policy; arithmetic alone does not establish completion.

If the prior week is not intentionally complete and refreshed, a structurally
ready target week must not be treated as the final weekly publication.

## Repository prerequisites and operator variables

Before production publication require `branch = main`, `main == origin/main`,
and a clean working tree. Use the configured project Python environment from the
repository root.

```powershell
git switch main
git pull --ff-only
git status
git branch --show-current
git rev-parse main
git rev-parse origin/main
```

STOP if any command fails, the branch is not main, the two revisions differ, or
the working tree is not clean. Do not publish from an uncommitted development
branch. Do not discard local changes merely to satisfy this gate.

Week 5 is the worked example; change the variables for later weeks:

```powershell
$season = 2026
$targetWeek = 5
$priorWeek = $targetWeek - 1
```

Execute phases in order and inspect each command's exit code and report before
continuing. PowerShell does not universally stop on a nonzero native-command exit;
use the explicit checks in the compact sequence. An unexpected failure is a STOP,
not permission to proceed with a partially refreshed snapshot.

## Phase 0 — Pre-refresh audit

Before writing anything, capture the current snapshot state with diagnostic reads:

```powershell
python scripts\modeling\validate_spread_home_margin_champion_readiness.py `
    --season $season `
    --week $targetWeek

python scripts\diagnostics\check_pbp_game_coverage.py `
    --seasons $season

python scripts\features\validate_team_game_pregame_pbp_features.py `
    --seasons $season

python scripts\modeling\validate_game_model_matrix.py `
    --seasons $season

python scripts\features\validate_team_game_elo_context.py `
    --seasons $season

python scripts\features\validate_team_game_elo_prospective.py `
    --seasons $season
```

Record all reports and investigate failures to identify the required refresh or
repair. These commands do not publish data. A pre-refresh readiness PASS does not
skip refresh when final publication requires newly completed games to be included.
A diagnostic failure never authorizes champion execution; post-refresh gates must
all pass.

### Week 5 pre-refresh historical reference

Already observed snapshot, captured **before Week 4 results were incorporated**.
These counts are historical reference evidence, not universal expectations or a
new audit performed while writing this runbook.

```text
Champion Readiness:
season                         2026
week                           5
cutoff                         2026-10-09T00:15:00+00:00
canonical week games           15
matrix week games              15
final week games               0
scheduled targets              15
training games                 2275
historical Elo rows            4550
expected historical Elo rows   4550
prospective Elo rows            30
expected prospective Elo rows  30
violation count                0
READINESS                      PASS

2026 PBP/Core:
raw PBP rows                   8311
raw PBP game IDs               48
Core games                     272
Core final games               48
Core scheduled games           224
final missing from PBP         0
PBP GAME COVERAGE              PASS

Pregame:
feature rows                   544
invariant violations           0

Matrix:
target games                   272
matrix rows                    272
invariant violations           0

2026 historical Elo:
eligible games                 48
actual team rows               96
expected team rows             96
violation count                0

2026 prospective Elo:
eligible games                 224
actual team rows               448
expected team rows             448
violation count                0
```

The **96** historical Elo rows are stored 2026 historical perspectives. The
**4550** historical Elo rows cover the champion's complete training population
across all eligible seasons through the Week 5 cutoff. They describe different
populations and must not be conflated. This structurally clean snapshot did not
yet establish final Week 5 publication readiness.

## Phase 1 — Schedule/Core refresh

```powershell
python scripts\ingestion\ingest_nflverse_schedules.py `
    --seasons $season

python scripts\core\publish_core_games.py `
    --seasons $season
```

Refresh schedule/status/kickoff/participants and publish canonical game state and
results. Establish which previous games are now final while retaining scheduled
future targets. STOP if ingestion or canonical publication fails; do not continue
on partially understood source identity/status errors.

## Phase 2 — PBP refresh and coverage gate

```powershell
python scripts\ingestion\ingest_nflverse_pbp.py `
    --seasons $season

python scripts\diagnostics\check_pbp_game_coverage.py `
    --seasons $season
```

Require `PBP GAME COVERAGE: PASS` and at minimum:

```text
Unresolved in Core        = 0
Final without ext ID      = 0
Final missing from PBP    = 0
structural integer issues = 0
```

STOP on failure. This gate prevents a newly final game from silently disappearing
from downstream PBP-derived features.

## Phase 3 — Canonical play events

```powershell
python scripts\core\publish_core_play_events.py `
    --seasons $season
```

STOP if canonical play publication fails.

## Phase 4 — Completed-game PBP features

```powershell
python scripts\features\publish_team_game_pbp_features.py `
    --seasons $season
```

Only completed canonical games feed this layer. STOP on publication failure.

## Phase 5 — Pregame PBP refresh

```powershell
python scripts\features\publish_team_game_pregame_pbp_features.py `
    --seasons $season

python scripts\features\validate_team_game_pregame_pbp_features.py `
    --seasons $season
```

Require **0 invariant violations**; STOP otherwise. Strict point-in-time semantics
remain `source game kickoff < target kickoff`.

## Phase 6 — Matrix V1 refresh

```powershell
python scripts\modeling\publish_game_model_matrix.py `
    --seasons $season

python scripts\modeling\validate_game_model_matrix.py `
    --seasons $season
```

Require **0 invariant violations** and **Target games == Matrix rows**. STOP
otherwise. Use `game_matrix_v1`; do not substitute Matrix V2.

## Phase 7 — Historical Elo refresh

```powershell
python scripts\features\publish_team_game_elo_context.py `
    --seasons $season

python scripts\features\validate_team_game_elo_context.py `
    --seasons $season
```

Require `violation_count = 0` and `actual_team_rows == expected_team_rows`; STOP
otherwise. The publisher replays required history from 2018 but synchronizes the
requested season according to the frozen Elo V1 contract.

## Phase 8 — Prospective Elo refresh

```powershell
python scripts\features\publish_team_game_elo_prospective.py `
    --seasons $season

python scripts\features\validate_team_game_elo_prospective.py `
    --seasons $season
```

Require `violation_count = 0` and `actual_team_rows == expected_team_rows`; STOP
otherwise.

## Phase 9 — Champion Readiness V1

After all upstream refreshes and gates:

```powershell
python scripts\modeling\validate_spread_home_margin_champion_readiness.py `
    --season $season `
    --week $targetWeek
```

Require `Violation count: 0` and `READINESS: PASS`. Review canonical week games,
Matrix week games, final week games, scheduled targets, training games, historical
and prospective Elo actual/expected rows, missing/extra Matrix games, missing
historical/prospective Elo games, metadata/pair violations, clock violations,
and predictor contract violations. STOP on any violation. Do not execute champion
after `READINESS: FAIL`.

### Expected Week N invariants

Use semantic relationships, not the worked example's counts:

```text
canonical_week_games == matrix_week_games
historical_elo_rows == 2 * training_games
prospective_elo_rows == 2 * scheduled_targets
missing_matrix_games == 0
extra_matrix_games == 0
missing_historical_elo_games == 0
missing_prospective_elo_games == 0
all violation categories == 0
```

Require at least one scheduled target and eligible training population. Cutoff
remains the minimum kickoff across the **FULL target week (final + scheduled)**,
never just scheduled targets. Training kickoff must be strictly before cutoff;
scheduled target kickoff must be at or after cutoff.

## Phase 10 — Operational publication decision

The human/operator must confirm both:

```text
A. Champion Readiness V1 = PASS
AND
B. Prior-week completion/refreshed-data policy has been satisfied
   for this publication
```

Only then classify the run as **FINAL PUBLICATION READY**. If A passes but B does
not, classify it as **STRUCTURALLY READY — DO NOT FINAL-PUBLISH YET**.

Record the intended prior-week population, completion review, and successful
refreshes in the evidence log. A clean coverage report for currently final games
alone does not establish that all intended prior-week games have become final.
Avoid concurrent upstream changes between readiness and inference: they use
separate snapshots. If relevant data changes, refresh and revalidate before
proceeding. Do not infer publication readiness from the reference counts.

## Phase 11 — Champion execution

```powershell
python scripts\modeling\run_spread_home_margin_champion.py `
    --season $season `
    --week $targetWeek
```

Require the frozen identities in the opening table for the champion output:
champion contract, active model, rollback model, Matrix,
historical Elo, and prospective Elo must match exactly. Readiness identity was
verified in Phase 9; it is not a separate model output identity.

Require `Predictions generated == scheduled targets from readiness`. Any exception
means **ACTIVE PUBLICATION FAILED**. Do not automatically execute rollback.

## Phase 12 — Output verification

Authoritative active-model paths remain:

```text
outputs/models/spread_home_margin_elo_v1/prospective/
artifacts/spread_home_margin_elo_v1/prospective/
```

```powershell
$weekTag = "season_{0}_week_{1:D2}" -f $season, $targetWeek
$outputRoot = Join-Path `
    "outputs\models\spread_home_margin_elo_v1\prospective" `
    $weekTag
$artifactRoot = Join-Path `
    "artifacts\spread_home_margin_elo_v1\prospective" `
    $weekTag
$manifestPath = Join-Path $outputRoot "manifest.json"
$predictionsPath = Join-Path $outputRoot "predictions.csv"
$artifactPath = Join-Path $artifactRoot "spread_home_margin_ridge_elo_v1.joblib"
Test-Path $manifestPath
Test-Path $predictionsPath
Test-Path $artifactPath
```

All must be `True`. File existence alone is insufficient: require the current
command to have succeeded and verify its metadata; old files from an earlier run
do not rescue a failed publication.

```powershell
$manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
$manifest
$predictions = Import-Csv $predictionsPath
$predictions.Count
```

Require:

```text
model_version           = spread_home_margin_ridge_elo_v1
matrix_version          = game_matrix_v1
historical_elo_version  = team_game_elo_context_v1
prospective_elo_version = team_game_elo_prospective_v1
target_season           = requested season
target_week             = requested week
target_rows             = readiness scheduled targets
prediction count        = manifest.target_rows = readiness scheduled targets
```

Also compare training cutoff and training-row count with the captured readiness
report; investigate differences before publication. Preserve the manifest's
training and target fingerprints as part of the output provenance.

## Phase 13 — Provenance hashes

```powershell
Get-FileHash $manifestPath -Algorithm SHA256
Get-FileHash $predictionsPath -Algorithm SHA256
Get-FileHash $artifactPath -Algorithm SHA256
```

Record these hashes as weekly provenance evidence. Do not rerun champion every
week solely to reproduce hashes. A byte-identical rerun is an optional stronger
diagnostic for reproducibility investigations or material operational changes.

## Explicit rollback procedure

Rollback is an operator-controlled incident decision, never automatic:

```powershell
python scripts\modeling\run_spread_home_margin_ridge_v1_prospective.py `
    --season $season `
    --week $targetWeek
```

Do not invoke rollback merely because active predictions look surprising. Use it
only after an explicit operational/model incident decision, record why, and use
the same refreshed upstream snapshot where possible. Preserve active and rollback
artifacts separately. Rollback outputs use the baseline's dedicated prospective
roots under `outputs/models/spread_home_margin_baseline_v1/prospective/` and
`artifacts/spread_home_margin_baseline_v1/prospective/`. Verify rollback identities,
counts, and hashes separately. Do not overwrite active-model evidence.

The rollback model remains `spread_home_margin_ridge_v1`. Running it does not
change champion activation or waive the publication-timing policy.

## Failure handling and stop conditions

| Stage or failure | Required response |
| --- | --- |
| Repository prerequisite failure | STOP; resolve before production work |
| Schedule/Core refresh failure | STOP; investigate identity/status errors |
| PBP ingestion or coverage FAIL | STOP |
| Core play-event publication failure | STOP |
| Completed-game PBP publication failure | STOP |
| Pregame PBP invariant violation | STOP |
| Matrix invariant violation or coverage mismatch | STOP |
| Historical Elo violation | STOP |
| Prospective Elo violation | STOP |
| Champion Readiness FAIL | STOP; no champion execution |
| Prior-week publication policy not satisfied | DO NOT FINAL-PUBLISH |
| Champion execution exception | ACTIVE PUBLICATION FAILED; no auto-fallback |
| Missing output file | Publication incomplete; do not release |
| Manifest identity mismatch | Publication invalid; do not release |
| Prediction count mismatch | Publication invalid; do not release |

Any publisher/validator nonzero exit also requires stopping. Resolve the cause,
refresh affected downstream layers, and repeat their gates before proceeding.

## Idempotency expectations

Many publishers are safely rerunnable and expose changed-row counts.
`rows_changed = 0` is not universally required on the first legitimate weekly
refresh. Nonzero changes are expected when new results, PBP, or statuses arrive.
Investigate unexpected large deltas instead of blindly accepting them. Validators
and readiness, not zero changed-row counts, are the final correctness gates;
publication-timing policy remains an additional requirement.

## Operational evidence log

Record manually for each final weekly publication; V1 adds no automated log store:

```text
season:
target week:
run date/time (include timezone):
git commit on main:
prior-week publication policy satisfied: yes/no
prior-week population/completion review and any resolved exceptions:
PBP coverage result:
Pregame validation result:
Matrix validation result:
Historical Elo validation result:
Prospective Elo validation result:

Readiness:
  cutoff:
  canonical week games:
  matrix week games:
  training games:
  scheduled targets:
  historical Elo actual/expected:
  prospective Elo actual/expected:
  violation count:

Champion:
  active model version:
  training rows:
  prediction count:

SHA256:
  manifest:
  predictions:
  artifact:

rollback used: yes/no
rollback reason, if applicable:
```

## Dependency graph

```text
NFLverse schedules
        ↓
core.game / core.game_result
        ├─────────────────────────────┐
        │                             │
NFLverse PBP                         Elo replay
        ↓                             │
raw.nflverse_pbp                      ├─ historical Elo
        ↓                             └─ prospective Elo
core.play_event                              │
        ↓                                    │
team_game_pbp                                │
        ↓                                    │
team_game_pregame_pbp                        │
        ↓                                    │
game_matrix_v1 ──────────────────────────────┘
        ↓
Champion Readiness V1
        ↓
FINAL PUBLICATION READY checkpoint
        ↓
Champion V1
        ↓
predictions + manifest + artifact
```

## Non-goals

V1 does not add an orchestration script, schedule jobs, poll sources automatically,
infer whether a prior week is complete, alter Readiness V1 semantics or champion
activation, change any model, tune anything, add automatic fallback, persist
predictions to PostgreSQL, or create a new prediction model version. The commands
below are a manual runbook, not a new repository executable.

## End-to-end canonical sequence

After repository prerequisites and the Phase 0 diagnostic capture, use this normal
final-publication sequence. Review each report against its phase's requirements.
The explicit prompt requires a human decision; it does not infer completion from
exit codes. No command in this document was executed to implement the runbook.

```powershell
$season = 2026
$targetWeek = 5
$priorWeek = $targetWeek - 1
$ErrorActionPreference = "Stop"

python scripts\ingestion\ingest_nflverse_schedules.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: schedule ingestion" }
python scripts\core\publish_core_games.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: Core games" }

python scripts\ingestion\ingest_nflverse_pbp.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: PBP ingestion" }
python scripts\diagnostics\check_pbp_game_coverage.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: PBP coverage" }

python scripts\core\publish_core_play_events.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: Core play events" }
python scripts\features\publish_team_game_pbp_features.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: completed-game PBP" }
python scripts\features\publish_team_game_pregame_pbp_features.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: pregame PBP publication" }
python scripts\features\validate_team_game_pregame_pbp_features.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: pregame PBP validation" }

python scripts\modeling\publish_game_model_matrix.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: Matrix publication" }
python scripts\modeling\validate_game_model_matrix.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: Matrix validation" }

python scripts\features\publish_team_game_elo_context.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: historical Elo publication" }
python scripts\features\validate_team_game_elo_context.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: historical Elo validation" }
python scripts\features\publish_team_game_elo_prospective.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: prospective Elo publication" }
python scripts\features\validate_team_game_elo_prospective.py --seasons $season
if ($LASTEXITCODE -ne 0) { throw "STOP: prospective Elo validation" }

python scripts\modeling\validate_spread_home_margin_champion_readiness.py `
    --season $season --week $targetWeek
if ($LASTEXITCODE -ne 0) { throw "STOP: Champion Readiness FAIL" }

# Review all gates and prior-week completion/refreshed-data policy in Phase 10.
$publicationDecision = Read-Host "Type FINAL PUBLICATION READY only if A and B both pass"
if ($publicationDecision -cne "FINAL PUBLICATION READY") {
    throw "STRUCTURALLY READY — DO NOT FINAL-PUBLISH YET"
}
# Transcribe these values from the successful readiness report, not the example.
$readyTargets = [int](Read-Host "Readiness scheduled targets")
$readyTraining = [int](Read-Host "Readiness training games")
$readyCutoff = [DateTimeOffset](Read-Host "Readiness cutoff (ISO UTC)")
if ($readyTargets -le 0 -or $readyTraining -le 0) { throw "Invalid readiness counts" }

python scripts\modeling\run_spread_home_margin_champion.py `
    --season $season --week $targetWeek
if ($LASTEXITCODE -ne 0) { throw "ACTIVE PUBLICATION FAILED; no auto-fallback" }

$weekTag = "season_{0}_week_{1:D2}" -f $season, $targetWeek
$outputRoot = Join-Path "outputs\models\spread_home_margin_elo_v1\prospective" $weekTag
$artifactRoot = Join-Path "artifacts\spread_home_margin_elo_v1\prospective" $weekTag
$manifestPath = Join-Path $outputRoot "manifest.json"
$predictionsPath = Join-Path $outputRoot "predictions.csv"
$artifactPath = Join-Path $artifactRoot "spread_home_margin_ridge_elo_v1.joblib"
foreach ($file in @($manifestPath, $predictionsPath, $artifactPath)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "Publication incomplete: $file"
    }
}
$manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
$predictions = @(Import-Csv $predictionsPath)
if ($manifest.model_version -cne "spread_home_margin_ridge_elo_v1" -or
    $manifest.matrix_version -cne "game_matrix_v1" -or
    $manifest.historical_elo_version -cne "team_game_elo_context_v1" -or
    $manifest.prospective_elo_version -cne "team_game_elo_prospective_v1" -or
    $manifest.target_season -ne $season -or $manifest.target_week -ne $targetWeek) {
    throw "Publication invalid: manifest identity mismatch"
}
if ($manifest.target_rows -ne $readyTargets -or
    $predictions.Count -ne $manifest.target_rows) {
    throw "Publication invalid: prediction count mismatch"
}
if ($manifest.training_rows -ne $readyTraining -or
    [DateTimeOffset]$manifest.training_cutoff_at -ne $readyCutoff) {
    throw "Publication invalid: readiness/training snapshot mismatch"
}
$manifest
$predictions.Count
Get-FileHash $manifestPath -Algorithm SHA256
Get-FileHash $predictionsPath -Algorithm SHA256
Get-FileHash $artifactPath -Algorithm SHA256
# Record the Phase 13 hashes and complete the manual operational evidence log.
```
