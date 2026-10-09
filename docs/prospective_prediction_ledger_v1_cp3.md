# Prospective Prediction Ledger V1 — CP3

Generation and publication remain separate commands. The V2 adapter reads a
trusted fitted joblib artifact, its prospective manifest, and predictions.csv.
It validates the fitted V2 contract, compares every non-pipeline artifact field
against the manifest, verifies the CSV SHA-256, and checks ordered game IDs,
row count, season/week, participants, and aware kickoff timestamps.

The backward-compatible prospective metadata additions are
`prediction_generated_at` (UTC clock sampled after prediction), `generator`
(`spread_home_margin_v2_prospective`), and manifest-only `predictions_sha256`.
No fitting, feature, target, cutoff, prediction value, or output path changes.
Older outputs without this provenance must be regenerated; their generation
time must not be reconstructed from file modification time or publication time.

Regeneration does not make historical predictions prospectively valid. A legacy
artifact for a future, unplayed target may become publishable after regeneration,
subject to every ledger validation. A legacy artifact for an already-started or
completed target must not be retrospectively backfilled into the prospective
ledger: regeneration after kickoff produces `prediction_generated_at` after
kickoff, which CP1 rejects. No synthetic timestamp, override, or historical
backfill bypass is permitted.

The adapter maps `model_version`, `matchup_feature_version`, and `target_name`
to the corresponding ledger fields. Model name is `spread_home_margin_v2`.
Training and target fingerprints retain their emitted semantic values. The
model artifact SHA-256 hashes the actual trusted joblib bytes. CSV home-margin
predictions become `predicted_value`; CP1 supplies the unchanged schema version.
Matrix V1 identity is independently validated by the V2 artifact contract.

## Explicit information cutoff

There is no canonical information cutoff in existing V2 outputs. Publication
requires an operator-supplied aware `--information-cutoff-at` representing the
latest information admitted to the run. It is not inferred from the training
cutoff, which may equal the first target kickoff. The operator is responsible
for the truth of this declaration; timestamp checks cannot prove upstream PIT.

Every candidate must satisfy cutoff <= generated <= kickoff and, separately,
cutoff < kickoff. Generation after kickoff is rejected even when the training
cutoff was valid. Invalid runs fail entirely before opening a DB transaction.

```powershell
python scripts/predictions/publish_prospective_prediction_ledger_v1.py `
  --predictions <prospective-run>/predictions.csv `
  --manifest <prospective-run>/manifest.json `
  --artifact <artifact-run>/spread_home_margin_ridge_matchup_v2.joblib `
  --information-cutoff-at "2026-10-08T12:00:00+00:00"
```

## Atomic publication

The generic publisher validates all candidates, then uses one `engine.begin()`
transaction with the existing append-only repository. All inserted/idempotent
outcomes commit together. Any immutable conflict raises an application error
and rolls back the whole batch, including new inserts. Conflict result counts
describe attempted operations, not durable inserts. Infrastructure exceptions
propagate distinctly and also roll back. No UPDATE or DELETE path is introduced.

The CLI reports model, season/week, attempted, inserted, already_published, and
conflicts. Success and identical reruns return 0. Immutable conflicts return 1
with publication keys and differing fields plus an explicit rollback message.
Artifact/domain validation failures return 1. No model runner publishes
automatically, and prospective evaluation is outside CP3.
