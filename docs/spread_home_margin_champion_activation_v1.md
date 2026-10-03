# Spread Home Margin Champion Activation V1

## Decision and scope

Champion contract: `spread_home_margin_champion_v1`.
Previous champion: `spread_home_margin_ridge_v1`.

**ACTIVE CHAMPION:** `spread_home_margin_ridge_elo_v1`

**ROLLBACK MODEL:** `spread_home_margin_ridge_v1`

Statistical promotion evaluates the frozen historical experiment evidence.
Production-capable implementation supplies validated training, artifacts, and
scheduled inference. Operational champion activation explicitly selects that
implementation for the canonical command. Rollback is a separate operator action,
not an automatic response to an active-model failure.

Phase A (`a21032c`) supplied Ridge V1 operational rollback parity. Phase B freezes
explicit active/rollback identities, checks them against the model packages, and
dispatches only to the existing Elo V1 prospective runner. Package identity drift,
active-model exceptions, missing Elo, incompatible result identities, mismatched
season/week, or empty targets fail closed. No runtime model selection, tuning,
automatic discovery, or automatic fallback is provided.

The wrapper preserves the underlying result and manifest. It performs no SQL,
feature construction, fitting, artifact copying, or reserialization. The existing
Elo runner owns the full-week cutoff, strict earlier-history training, read-only
snapshot, joins, predictions, and output validation. Frozen model, feature,
Matrix, migration, and historical evaluation implementations remain unchanged.

## Frozen historical evidence

These are previously frozen historical experiment results supplied for this
activation record, not newly recomputed evidence. No historical experiment was
rerun or tuned for this activation.

| Metric | Historical Elo treatment OOF | Historical Ridge control OOF |
| --- | --- | --- |
| MAE | 10.949409316437436 | 11.06074135802531 |
| RMSE | 14.041122893571284 | 14.176556215118117 |

- MAE improvement: `0.11133204158787535`
- RMSE improvement: `0.13543332154683263`
- Paired MAE 95% CI: `[0.014838794382581377, 0.20742799806924175]`
- Paired MSE improvement 95% CI: `[0.9201938243676985, 6.743232189954076]`

## Previously completed operational evidence

The following supplied validation records predate Phase B. They do not represent
a new execution of the champion command.

| Check | Elo V1 Week 4 | Ridge V1 rollback Week 4 |
| --- | --- | --- |
| Training rows | 2275 | 2275 |
| Targets | 16 | 16 |
| Cutoff | 2026-10-02T00:15:00+00:00 | 2026-10-02T00:15:00+00:00 |
| Byte-identical rerun | PASS | PASS |
| Same ordered target IDs as Elo | Reference | PASS |

Ridge rollback hashes:

```text
manifest
96A8FC49A24F287BA812A2D6E319A15D984165360F10E1F6BE7FE2C6826F8D2C
predictions
9F0C92980A82F89AAAE9CD457B8C486DCE4559BFBAB646114F2179B68C9793F6
artifact
09D228F18E14D0EE35B2AE8A5F1A7E6A193B450A482FBA787961389969B28A52
```

Previously validated Elo hashes:

```text
manifest
42F061DCA339972272FED685796F3AF63583110F3CC3AE19F58D7DFC393DA4B2
predictions
8371EBA301D519956C13E570C17F31DE5B93E4AC5156CDB7681A629DF1D66B4D
artifact
C60B117918752AE11A7FC7300077B7849769C42AD93FA803BCA99D5F47F3CE38
```

## Activation gates

With Phase A rollback parity and Phase B's explicit selection contract:

| Gate | Result |
| --- | --- |
| 1. Prospective scheduled-game Elo contract frozen | PASS |
| 2. Prospective Elo synthetic/offline validation | PASS |
| 3. Prospective Elo operational coverage | PASS |
| 4. Elo production model/artifact contract | PASS |
| 5. Exact frozen 122-feature training contract | PASS |
| 6. Artifact validation | PASS |
| 7. Scheduled inference without labels | PASS |
| 8. Matrix + Elo fail-closed joins | PASS |
| 9. End-to-end operational smoke | PASS |
| 10. Ridge V1 operational rollback parity | PASS |
| 11. No additional historical OOF tuning | PASS |
| 12. Explicit champion activation contract | PASS |

Activation does not claim betting profitability, ATS edge, universal seasonal
superiority, probability calibration, or future guaranteed superiority. This
new decision record preserves the historical promotion-review document's original
state.

## Operator commands and output ownership

Canonical champion command (not run during Phase B implementation):

```powershell
python scripts/modeling/run_spread_home_margin_champion.py `
    --season 2026 `
    --week 4
```

Explicit operator rollback:

```powershell
python scripts/modeling/run_spread_home_margin_ridge_v1_prospective.py `
    --season <season> `
    --week <week>
```

Both accept operational `--output-dir` and `--artifact-dir` overrides. The champion
CLI does not accept model selection, fallback, rollback, or tuning flags. Printing
the rollback identity does not mean rollback executed.

Authoritative active-model outputs remain under:

```text
artifacts/spread_home_margin_elo_v1/prospective/
outputs/models/spread_home_margin_elo_v1/prospective/
```

The existing `season_<season>_week_<week:02d>/` directories contain the model
artifact, `predictions.csv`, and `manifest.json`. No duplicate champion artifact,
CSV, or manifest is created. No predictions are persisted to PostgreSQL.
