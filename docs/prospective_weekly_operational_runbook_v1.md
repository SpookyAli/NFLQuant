# Prospective Weekly Operational Runbook V1

Manual procedure: canonical schedule/data ready → prospective V2 generation →
artifact verification → truthful information cutoff recorded → immutable ledger
publication → games occur → canonical results ingested → prospective evaluation.

**Predictions must be generated and published before kickoff to count as
prospectively evaluable.** Historical predictions must never be regenerated after
kickoff and backfilled into the prospective ledger as if they were prospective.
The operator's stricter future-kickoff gate below provides time for publication.

V1 is intentionally manual. It adds no weekly orchestrator, scheduled task, cron,
automatic publication/evaluation/retries, or historical backfill. Review friction
after 1–2 real weekly runs before designing automation. Commands below are for
the operator's real run; reading or validating this document must not execute them.

## Temporal contract

| Timestamp | Meaning |
| --- | --- |
| information_cutoff_at | Operator-declared latest real instant of information admitted to the prediction snapshot; never the training cutoff |
| prediction_generated_at | One aware UTC generation timestamp sampled after prediction, shared by the run |
| published_at | PostgreSQL CURRENT_TIMESTAMP when inserted; this is the transaction timestamp, not a commit timestamp |
| kickoff_at | Frozen aware kickoff carried by the ledger prediction |

Normal operational ordering is information cutoff ≤ generation ≤ publication ≤
kickoff. CP1 enforces cutoff ≤ generation ≤ kickoff and, independently, cutoff <
kickoff. Evaluation additionally requires published_at ≤ **frozen** kickoff.
There is no separate persisted generation ≤ publication constraint. PostgreSQL's
publication timestamp does not prove when commit completed: confirm publication
completed before kickoff, keep transactions short, and verify stored clocks.
Current rescheduling does not rewrite the frozen boundary.

## Phase 0 — Environment / repository preflight

```powershell
Set-Location D:\PycharmProjects\NFLQuant
git status --short
# STOP on local changes before switching/updating.
git switch main
git pull --ff-only origin main
git status --short
. .\.venv\Scripts\Activate.ps1
python -c "import sys; print(sys.executable)"
python -m alembic heads
python -m alembic current
```

Confirm the intended database through existing `.env`/environment configuration:
`NFL_QUANT_DATABASE_URL`, `NFL_QUANT_ENVIRONMENT`, and `NFL_QUANT_SQL_ECHO`.
Do not print credentials. All CLIs use the existing `build_engine`/Settings path.
Compare database current revision with repository head. STOP on mismatch and use
the separately approved migration procedure; do not automatically upgrade weekly.

Define this run's actual inputs; season/week below are examples, not a selected run:

```powershell
$season = 2026
$week = 6
$model = 'spread_home_margin_v2'
$modelVersion = 'spread_home_margin_ridge_matchup_v2'
$target = 'target_home_margin'
$featureVersion = 'spread_matchup_interactions_v1'
$runName = 'season_{0}_week_{1:D2}' -f $season, $week
$outputRoot = 'outputs/models/spread_home_margin_v2/prospective'
$artifactRoot = 'artifacts/spread_home_margin_v2/prospective'
$predictions = Join-Path (Join-Path $outputRoot $runName) 'predictions.csv'
$manifest = Join-Path (Join-Path $outputRoot $runName) 'manifest.json'
$artifact = Join-Path (Join-Path $artifactRoot $runName) "$modelVersion.joblib"
```

Check `$LASTEXITCODE` after each native command; STOP on nonzero. Save command
summaries in the manual record. Do not commit credentials or generated outputs.

## Phase 1 — Canonical data readiness

If schedule refresh is required, the established sequence is:

```powershell
python scripts/ingestion/ingest_nflverse_schedules.py --seasons $season
python scripts/core/publish_core_games.py --seasons $season
```

These commands write source/core data and cover the entire requested season.
They are not ledger publication. Check each command succeeds before proceeding.
Core teams/source mappings must already be established.

There is no dedicated target-week schedule verification CLI. Use existing engine
and a bound read-only query to inspect canonical identity/status/scores:

```powershell
@'
import sys
from sqlalchemy import text
from nfl_quant.db.engine import build_engine
engine = build_engine()
try:
    with engine.connect() as c:
        with c.begin():
            c.execute(text("SET TRANSACTION READ ONLY"))
            rows = c.execute(text("""
                SELECT g.game_id, g.season, g.week, g.kickoff_at, g.game_status,
                       r.home_score, r.away_score
                FROM core.game g LEFT JOIN core.game_result r ON r.game_id=g.game_id
                WHERE g.season=:season AND g.week=:week
                ORDER BY g.kickoff_at,g.game_id
            """), dict(season=int(sys.argv[1]), week=int(sys.argv[2]))).mappings().all()
            for row in rows:
                print(dict(row))
            print("Canonical games:", len(rows))
finally:
    engine.dispose()
'@ | python - $season $week
```

Record expected full-week games and the scheduled target subset, canonical IDs,
aware kickoffs, and statuses. Confirm count against the approved weekly schedule;
do not assume every week has 16 games. For the first cycle prefer a wholly future
week. A scheduled status alone does not prove kickoff is still future.

## Phase 2 — Prospective model readiness

V2 consumes `game_matrix_v1` and fits its frozen Ridge/matchup architecture for
each run. **No weekly champion selection is required.** The champion Elo runner
is a separate workflow, not a prerequisite for this V2 publication adapter.
No pretrained artifact is required as generation input; the trusted artifact
needed for publication is generated by this run.

Confirm upstream PBP and pregame features are current using their existing
contracts in `team_game_pregame_pbp_features.md` and `game_model_feature_matrix.md`.
If Matrix V1 needs refresh after approved upstream processing:

```powershell
python scripts/modeling/publish_game_model_matrix.py --seasons $season
python scripts/modeling/validate_game_model_matrix.py --seasons $season
```

The publisher has optional `--batch-size` (default 500). The validator must report
zero violations; verify training history is ready too, not only target-season rows.
The model loads the **full requested week**, accepts final/scheduled statuses,
uses its minimum kickoff as training cutoff, and scores only scheduled rows.
Training uses final labeled Matrix V1 rows with kickoff strictly before cutoff.
Season must be integer ≥2018 and week integer ≥0 for generation; ledger and
evaluation require positive week, so use a positive canonical week for this flow.

## Phase 3 — Generate predictions

Do not overwrite an earlier run's artifact set. Defaults reuse season/week paths;
for an intentional additional pre-kickoff cycle choose distinct approved roots
and recompute the three paths above. Preserve each published set byte-for-byte.

```powershell
python scripts/modeling/run_spread_home_margin_v2_prospective.py `
  --season $season --week $week `
  --output-dir $outputRoot --artifact-dir $artifactRoot
```

Only season/week are required; roots are optional with the defaults defined above.
Expected outputs: predictions.csv, manifest.json, and the V2 joblib at `$artifact`.
Expected rows equal scheduled targets. Generation uses one read-only REPEATABLE
READ data snapshot, closes it, then fits/scores locally. Record training cutoff,
training rows/seasons, target IDs/count, and output paths from metadata.

## Phase 4 — Verify generated artifacts

```powershell
$metadata = Get-Content -Raw -LiteralPath $manifest | ConvertFrom-Json
$predictionRows = @(Import-Csv -LiteralPath $predictions)
$artifactHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $artifact).Hash.ToLowerInvariant()
$predictionHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $predictions).Hash.ToLowerInvariant()
$metadata
$predictionRows | Select-Object game_id, season, week, kickoff_at
$artifactHash
```

GO only when scope, scheduled IDs and expected row count agree with Phase 1,
there are no duplicates, and every target kickoff is still future in UTC. Confirm
model version `$modelVersion`, matrix `game_matrix_v1`, target `$target`, matchup
feature version `$featureVersion`, nonblank training_data_fingerprint and
target_data_fingerprint, generator `spread_home_margin_v2_prospective`, aware
prediction_generated_at, and `$predictionHash` = manifest predictions_sha256.
Model name `$model` is supplied by the adapter, not a manifest field.
The manifest does not contain an artifact SHA-256: record `$artifactHash`, then
confirm the adapter derives the same digest from the trusted joblib bytes.

**STOP if there is no trusted model artifact for this prospective run.** Joblib
must come from this trusted generation, not an untrusted download. The adapter
validates its fitted contract and compares all non-pipeline metadata to manifest.
The offline adapter gate in Phase 5 completes that verification.
**DO NOT PUBLISH if any target kickoff has already occurred.** No override exists.

## Phase 5 — Record information cutoff

Record the latest real instant of information admitted to the prediction snapshot,
with evidence of the data boundary. It must not be selected merely to pass checks.
The runner supplies a training cutoff but does not supply an information cutoff
or a machine-attested source admission boundary. Establish that evidence manually
during data readiness/snapshot preparation; STOP if it cannot be established.

Use an aware ISO 8601 value (format example only: `2026-10-08T12:00:00-06:00`).
Do not substitute file modification time, publication time, training cutoff, or
a retrospectively invented timestamp. Cutoff must be ≤ generation and < every
target kickoff. If the truthful cutoff fails, the run is not publishable.

```powershell
$informationCutoff = Read-Host 'Enter the evidenced aware information cutoff'
# Offline validation: no connection opened, no publication.
@'
import hashlib, sys
from datetime import UTC, datetime
from pathlib import Path
from nfl_quant.predictions.prospective_ledger.spread_home_margin_v2_adapter import load_predictions, parse_timestamp
records = load_predictions(sys.argv[1], sys.argv[2], sys.argv[3],
    information_cutoff_at=parse_timestamp(sys.argv[4]))
assert all(r.kickoff_at > datetime.now(UTC) for r in records), "DO NOT PUBLISH: kickoff occurred"
assert all(r.model_artifact_sha256 == hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest() for r in records)
print("Validated candidates:", len(records))
for r in records:
    print(r.publication_key, r.game_id, r.kickoff_at)
'@ | python - $predictions $manifest $artifact $informationCutoff
```

Retain publication keys and hashes in the operator record. Legacy artifacts missing
generation/checksum provenance may need regeneration only for future targets.
Regeneration after kickoff produces generation > kickoff and cannot backfill
the prospective ledger.

## Phase 6 — Publish to ledger

Recheck all target kickoffs immediately before running this write command:

```powershell
python scripts/predictions/publish_prospective_prediction_ledger_v1.py `
  --predictions $predictions --manifest $manifest --artifact $artifact `
  --information-cutoff-at $informationCutoff
```

All four arguments are required. First successful run: attempted N, inserted N,
already_published 0, conflicts 0. An identical rerun: attempted N, inserted 0,
already_published N, conflicts 0. Exit 0 means success/idempotence; validation
or immutable conflict returns 1; bad arguments return 2; infrastructure failure
propagates nonzero. Review output and command completion time, not just counts.
Any conflict rolls back the entire batch, including new insert attempts.
**CONFLICT != retry with overwrite.** There is no overwrite path.

## Phase 7 — Verify publication

No dedicated publication-verification CLI exists. Use adapter-derived keys and
the existing repository lookup under a read-only snapshot:

```powershell
@'
import sys
from sqlalchemy import text
from nfl_quant.db.engine import build_engine
from nfl_quant.predictions.prospective_ledger.repository import get_publication
from nfl_quant.predictions.prospective_ledger.spread_home_margin_v2_adapter import load_predictions, parse_timestamp
records = load_predictions(sys.argv[1],sys.argv[2],sys.argv[3], information_cutoff_at=parse_timestamp(sys.argv[4]))
engine = build_engine()
try:
    with engine.connect() as c:
        c = c.execution_options(isolation_level="REPEATABLE READ")
        with c.begin():
            c.execute(text("SET TRANSACTION READ ONLY"))
            for expected in records:
                stored = get_publication(c, expected.publication_key)
                assert stored is not None and stored.prediction == expected, "Publication payload mismatch"
                assert stored.published_at <= stored.prediction.kickoff_at, "Not prospectively published"
                print(stored.publication_key, stored.prediction.game_id, stored.published_at)
            print("Verified publications:",len(records))
finally:
    engine.dispose()
'@ | python - $predictions $manifest $artifact $informationCutoff
```

This verifies this exact run, not just all rows for one season/week. Preserve
model/version/target, IDs, stored publication timestamps, no-conflict result,
and actual completion time. Post-kickoff persisted rows remain immutable but
are excluded by prospective evaluation; do not repair their clocks.

## Phase 8 — Game window / no-touch period

Do not modify ledger rows, regenerate and replace predictions, alter timestamps,
backfill missed publications after kickoff, or reinterpret information cutoff.
A missed valid pre-kickoff publication is absent from true prospective evaluation.

## Phase 9 — Ingest final results

After games complete, refresh NFLverse schedules and publish canonical core data:

```powershell
python scripts/ingestion/ingest_nflverse_schedules.py --seasons $season
python scripts/core/publish_core_games.py --seasons $season
```

This is the existing result workflow, not a separate invented ingestion command.
The core publisher synchronizes core.game status and core.game_result scores;
canonical normalization derives final status from paired source score availability.
Re-run the Phase 1 read-only inspection. Confirm expected result count, `final`
status, and both nonnegative integer scores. Scores alone are insufficient at
evaluation time: CP2 explicitly requires canonical `final`. Ties are valid.
Postponed, scheduled, cancelled, and in-progress games remain unevaluated.

## Phase 10 — Run prospective evaluation

```powershell
python scripts/predictions/run_prospective_evaluation_v1.py `
  --model-name $model --model-version $modelVersion `
  --season $season --week $week --target-name $target
```

Every argument is required. Evaluation reads persisted ledger and canonical
results in one REPEATABLE READ read-only snapshot; it never reruns a model.
Output includes total publications and evaluable_count, not_final_yet_count,
not_prospectively_published_count, unsupported_target_count, invalid_final_result_count.
Only evaluable publications enter metrics. Unsupported explicitly requested target
fails before DB access. Empty/zero-evaluable queries succeed with metrics unavailable.
Application/database failures return 1; argparse failures return 2.

Error = predicted − actual; MAE = mean(abs(error)); RMSE = sqrt(mean(error²));
Bias = mean(error). Positive bias overestimates home margin. No internal rounding.
Metrics are **publication-level**, not unique-game-weighted: every eligible cutoff
publication contributes separately; no automatic latest-publication selection.

## Phase 11 — Record weekly evaluation

Copy this template into the approved manual operational record; no evaluation table
or new output format is introduced. Preserve artifact hashes/keys and earlier
summaries with it. Re-evaluations can change as canonical results are corrected.

```text
Run date / repository commit:
Season / week:
Model / model version / target / feature version:
Expected full-week games / scheduled targets:
Artifact paths / artifact SHA-256 / predictions SHA-256:
Training cutoff / training fingerprint / target fingerprint:
Information cutoff / evidence:
Prediction generated at / generator:
Publication keys / game IDs / stored published_at values:
Publication completed at / attempted / inserted / already_published / conflicts:
Evaluation run date:
Publications / evaluable:
Not final yet / not prospectively published:
Unsupported target / invalid final result:
Publication-level MAE / RMSE / Bias (or unavailable):
Notes / incidents:
```

## Phase 12 — Git / operational closeout

```powershell
git status --short
```

Normal operations create no tracked code changes. outputs/, artifacts/, and logs/
are ignored. Preserve generated artifacts according to the operator's local
retention procedure; do not commit generated predictions, secrets, or summaries.

## Failure matrix

| Condition | Classification | Safe response |
| --- | --- | --- |
| Generation fails | STOP | Fix readiness/cause; generate only while targets remain future |
| Missing trusted artifact | STOP | Locate this run's trusted output; no arbitrary substitution |
| Manifest/checksum mismatch | STOP | Investigate mixed/corrupt artifact sets; never publish mismatched files |
| Cutoff after generation | STOP | Audit genuine boundary; no timestamp adjustment to pass checks |
| Cutoff at/after kickoff | STOP | Run is not publishable; no override |
| Game started before publication | STOP | Missed prospective cycle; no retrospective repair |
| Ledger CONFLICT | STOP | Investigate immutable payload mismatch; never overwrite |
| All ALREADY_PUBLISHED | EXPECTED | Idempotent success; verify original stored timestamps |
| Some games not final | EXPECTED | Refresh canonical results later, then rerun evaluation |
| Invalid final score | STOP | Investigate canonical ingestion; never substitute local scores |
| Unsupported target | STOP | Use supported canonical target; do not reinterpret values |
| Database unavailable | RETRYABLE | Restore access; before publication recheck every kickoff and existing keys; no blind retries |
| Zero evaluable | EXPECTED or investigate | Review scope/status counts; wait for finals or investigate missing/ineligible publications |

## Operational principles

- **Immutable means immutable:** no correction/overwrite of published predictions.
- **Missing is better than backfilled:** missed publication stays missing from prospective evaluation.
- **Generation != publication:** pre-kickoff generation with post-kickoff publication is ineligible.
- **Training cutoff != information cutoff:** never substitute them.
- **Canonical results only:** no local CSV or ad-hoc score files for evaluation.
- **Evaluation never reruns the model:** frozen persisted publications are prediction truth.

## First real-run checklist

- [ ] main current and clean; environment/database/revision checked
- [ ] target schedule and Matrix V1 readiness verified
- [ ] prospective predictions generated
- [ ] trusted model artifact and row count verified
- [ ] manifest/checksums/identities/provenance verified
- [ ] every target kickoff still future
- [ ] truthful information cutoff and evidence recorded
- [ ] offline adapter validation passed
- [ ] ledger publication succeeded with no conflicts
- [ ] stored timestamps verified; publication completed before kickoff
- [ ] canonical final results later ingested and checked
- [ ] evaluation executed; eligibility counts reviewed
- [ ] publication-level MAE/RMSE/Bias recorded
- [ ] incidents documented; git closeout clean
