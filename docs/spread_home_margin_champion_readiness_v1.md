# Spread Home Margin Champion Readiness V1

`spread_home_margin_champion_readiness_v1` is a read-only operational gate for
`spread_home_margin_champion_v1`, whose active model remains
`spread_home_margin_ridge_elo_v1`. The explicit rollback remains
`spread_home_margin_ridge_v1`. Readiness does not alter activation.

## Dependencies and population

The CLI calls champion readiness, which validates the existing champion identity
contract and Elo V1's frozen 120 Matrix predictors plus HOME/AWAY Elo ratings
(122 raw predictors). It reuses Elo V1 dataset bulk selectors, normalization,
clock validation, and the full-week cutoff helper. Baseline Matrix feature and
target conversion validate predictors and labels without constructing a pipeline.
Elo pair checks are independent of the inference join and report coverage issues.

The requested canonical `core.game` week must be nonempty and contain only regular
or postseason games with final/scheduled status, unique IDs, distinct valid teams,
boolean neutral-site metadata, and timezone-aware kickoffs. Matrix V1 must cover
exactly that canonical game-ID set. Missing and extra Matrix games are reported
separately. Season, week, kickoff, participants, status, phase, and neutral-site
metadata must agree. Unsupported statuses and preseason targets fail closed.

Cutoff is the minimum kickoff across the **full Matrix week**, including finals.
Only scheduled rows are targets; they require null labels and kickoff at or after
cutoff. Training is Matrix V1 final, labeled, and strictly before cutoff. Training
labels must be finite. Training and targets must be unique and disjoint. A game
that finishes during the requested week cannot enter training on a rerun.
The underlying selectors order by kickoff and game ID; pair checks likewise use
canonical kickoff/game-ID order. Permitted null Matrix predictors remain allowed;
missing, invalid object, and infinite predictors fail.

## Elo coverage

Every training game requires exactly two `team_game_elo_context_v1` perspectives;
every scheduled target requires exactly two `team_game_elo_prospective_v1`
perspectives. Both check version, distinct HOME/AWAY team coverage, orientation,
opponent, season/week/phase, target kickoff, neutral-site agreement, finite non-null
rating, and nonempty source fingerprint. No missing rating defaults to 1500.
Reports include actual/expected counts, missing-game counts, and pair violations.
A missing game means fewer than two available perspectives; malformed pairs are
also recorded as pair violations.

## Snapshot and report

All reads use one connection and one REPEATABLE READ transaction with
`SET TRANSACTION READ ONLY`. The valid path uses five bulk SELECTs: canonical week,
Matrix week, training Matrix, historical Elo, prospective Elo. No per-game queries
are issued. If no valid cutoff can be derived, training reads are skipped and
readiness fails. The transaction and connection close before assessment and CLI
reporting. There are no manual commits or database mutations.

An immutable report provides identities, cutoff, populations, coverage and clock
counts, predictor violations, a tuple of diagnostic violations, total violation
count, and `ready`. PASS requires every invariant to pass. Counts can overlap:
a missing perspective contributes both a missing-game and a pair violation.
The CLI prints PASS with exit 0, or FAIL and concise violations with nonzero exit.
Invalid request/connection failures also terminate nonzero; no inference follows.
Readiness describes the loaded snapshot, not a guarantee against later database
changes before a separate inference invocation.

## Canonical command

```powershell
python scripts/modeling/validate_spread_home_margin_champion_readiness.py `
    --season 2026 `
    --week 5
```

This command was not run live as part of implementation. V1 accepts only season
and week. It creates no JSON, CSV, manifests, artifacts, or output directories.

## Non-goals

No model running, fitting, prediction, pipeline construction, artifact operations,
automatic fallback, rollback invocation, runtime champion selection, activation
changes, model/feature/Matrix changes, migrations, prediction persistence,
historical OOF reruns, or tuning. The activation decision record remains unchanged.
