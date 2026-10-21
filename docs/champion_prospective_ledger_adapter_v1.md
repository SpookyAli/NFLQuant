# Champion Prospective Ledger Adapter V1

This adapter reuses the generic prospective ledger, atomic publisher, and
Prospective Evaluation V1. No migration or second ledger is needed. It adds no
automatic publication, rollback, fallback, predictor, or model-selection change.

The production Elo runner owns the fitted joblib and publication metadata.
The manifest remains equal to artifact metadata excluding fitted_pipeline,
after JSON tuple/list normalization. CSV ordering and columns are unchanged.
The exact final UTF-8 CSV bytes are constructed in memory and hashed before
artifact/manifest finalization; predictions_sha256 is present in both.

## Four clocks

- training_cutoff_at: football/model training eligibility boundary, the earliest
  kickoff of the full requested week. Final labeled history remains strictly earlier.
- information_cutoff_at: aware UTC wall-clock time captured after the single
  Matrix/historical-Elo/prospective-Elo input snapshot and connection close.
  No subsequent database information is admitted for that prediction batch.
- prediction_generated_at: one aware UTC time after predictions are generated
  and validated finite, before publication files are finalized.
- published_at: server-generated insertion transaction timestamp in the immutable
  ledger; it is not the generation time or the transaction commit time.

These represent different events, not interchangeable timestamps. Enforced:
information cutoff <= generation <= every frozen target kickoff, and information
cutoff < every target kickoff. Failure stops before publication files are written.
The pure file-producing layer requires an explicit information cutoff from its
caller; the operational runner supplies its snapshot-completion time.

## Identities and trust

Model family: `spread_home_margin_champion`; model version:
`spread_home_margin_ridge_elo_v1`. Feature-set identity is the explicit composition
`game_matrix_v1+team_game_elo_context_v1+team_game_elo_prospective_v1`, retaining
the two Elo predictors rather than claiming Matrix V1 alone. Target is the
canonical `target_home_margin`. Generator is the stable operational constant
`spread_home_margin_ridge_elo_v1_prospective`.

The adapter validates frozen identities, exact columns, scope, ordered unique IDs,
counts, participants, finite values, checksums, fingerprints, and aware clocks.
It calculates model_artifact_sha256 directly from exact artifact bytes and never
loads joblib. Artifact ownership/manifest correspondence belongs to the producing
model; checksum validation is not authentication. Use only a trusted, matched
publication set. No adapter clock or manual timestamp override exists.

```powershell
python scripts/predictions/publish_spread_home_margin_champion_ledger_v1.py `
  --predictions <future-run>/predictions.csv `
  --manifest <future-run>/manifest.json `
  --artifact <trusted-future-run>/spread_home_margin_ridge_elo_v1.joblib
```

The existing V2 publication CLI remains unchanged. The Champion CLI uses the
existing Settings/build_engine configuration and generic publish_batch: successful
new rows or identical reruns exit 0; validation or immutable conflicts exit 1;
argument errors exit 2. Counts are attempted/inserted/already_published/conflicts.
Any conflict rolls back the entire batch; no overwrite path exists. Infrastructure
errors remain distinguishable and propagate nonzero. Evaluation uses the generic
home-margin reader unchanged and requires published_at <= frozen kickoff.

## Historical boundary

Week 5 is not backfilled. Week 6 had no publication. Week 7 is not backfilled.
Existing Week 5 and Week 7 outputs remain untouched. They lack the new native
timestamp provenance and must not be regenerated or retrospectively inserted.
The first ledger-native Champion week will be a future publication after this
change is merged. Preserve every publication artifact set and publish with time
remaining before kickoff; a pre-kickoff artifact inserted after kickoff is not
prospectively evaluable.
