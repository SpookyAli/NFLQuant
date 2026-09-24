# Model Feature Matrix V1

`models.game_feature_matrix` is a shared input matrix for future Spread and Totals
models, with **one row per canonical target game and matrix version**. It is a
lossless home/away pivot of pregame features, not a trained model or prediction.
Only `final` and `scheduled` games are published. Unsupported statuses are not
selected. Malformed supported targets fail validation rather than disappearing.

Application version: `GAME_MODEL_MATRIX_VERSION = "game_matrix_v1"`. The source
version is imported from `TEAM_GAME_PREGAME_PBP_FEATURE_VERSION`.

## Consumer contracts

The package publicly exposes disjoint `MODEL_FEATURE_COLUMNS`,
`MODEL_TARGET_COLUMNS`, and `MODEL_METADATA_COLUMNS`. The table has 139 columns:
120 predictors, two targets, and 17 metadata columns. Future training code must
select the explicit predictor contract, never every numeric table column.

### Predictors: exactly 120

Two game predictors: `neutral_site`, `is_postseason`. The latter is true exactly
when `core.game.season_phase == "postseason"`.

For each side `home`, `away`, include these five context predictors (10 total):

```text
{side}_history_games_prior
{side}_season_games_prior
{side}_l3_games
{side}_l5_games
{side}_season_games
```

For each side and each window `l3`, `l5`, `season`, include all 18 metrics below
as `{side}_{window}_{metric}` (108 total):

```text
offense_epa_per_play
offense_success_rate
offense_explosive_rate
offense_dropback_rate
neutral_dropback_rate
offense_plays_per_drive
offense_avg_game_clock_seconds_between_plays
offense_plays_per_game
offense_drives_per_game
defense_epa_allowed_per_play
defense_success_rate_allowed
defense_explosive_rate_allowed
defense_dropback_rate_faced
neutral_dropback_rate_faced
defense_plays_per_drive_allowed
defense_avg_game_clock_seconds_between_plays_allowed
defense_plays_per_game
defense_drives_faced_per_game
```

The exact tuple order is defined in `definitions.py`, deriving the rolling order
from the existing pregame contract. Every source value is copied without
imputation, scaling, matchup deltas, offense/defense blending, or interactions.
Null rolling values remain null, including cold starts. Context counts quantify
history depth and are genuine predictors. Canonical team IDs are metadata only.

### PostgreSQL identifier limit

The full home/away SEASON defensive clock-average names are 64 bytes, exceeding
PostgreSQL's standard 63-byte identifier limit. The public contract retains the
full names. Only these two physical columns abbreviate `seconds` to `secs`:

```text
home_season_defense_avg_game_clock_secs_between_plays_allowed
away_season_defense_avg_game_clock_secs_between_plays_allowed
```

`MATRIX_STORAGE_NAMES` exposes the logical-to-physical mapping. Writes translate
column identifiers; `load_stored_matrix` restores full logical names after reading
(PostgreSQL also limits SELECT aliases). Consumers using direct SQL must apply
this mapping. No implicit database truncation is relied upon.

### Targets: exactly two

`MODEL_TARGET_COLUMNS` is:

```text
target_home_margin
target_total_points
```

Final-game labels use only `core.game_result`:

- `target_home_margin = home_score - away_score` (negative for an away win).
- `target_total_points = home_score + away_score`.

A final game without a matching result fails publication. Scheduled games always
have both labels null, even if a result row exists. Labels never enter
`MODEL_FEATURE_COLUMNS`. Raw scores are not stored. There are no ATS, cover,
over/under, push, or market-relative targets.

### Metadata: exactly 17

```text
game_feature_matrix_id
game_id
season
season_phase
week
kickoff_at
home_team_id
away_team_id
game_status
matrix_version
source_feature_version
home_source_fingerprint
away_source_fingerprint
source_max_updated_at
source_fingerprint
created_at
updated_at
```

## Source pairing and temporal guarantees

One bulk query per requested season reads only `core.game`, `core.game_result`,
and `features.team_game_pregame_pbp`. Left joins retain missing sources for explicit
Python errors. The query counts all source-version pregame rows per game, detecting
extra perspectives as well as missing ones. Both rows must have the correct game,
team, opponent, orientation, kickoff, and pregame feature version. Their underlying
source_feature_version values must agree. Re-publish upstream pregame features
when schedule changes make the pair stale.

The matrix inherits pregame's strict prior-kickoff history: **game-order PIT-safe,
not source-revision historical availability-safe**. Current reconstructed source
revisions may incorporate later corrections. No availability timestamps are
invented. Final labels are present only to reconstruct training datasets; they
must never be used as predictors.

## Market boundary

No raw schedules, betting lines, prices, odds, or market-derived columns are read.
Historical schedule market fields are not under an owned PIT snapshot architecture.
Market comparison belongs to a later pricing layer, separate from this predictive
matrix. No models, probabilities, EV, betting decisions, or predictions are created.

## Provenance and idempotence

Store each pregame row's fingerprint and the maximum of those two rows' updated_at
timestamps. Neither core.game.updated_at nor game_result.recorded_at is read or
used. source_max_updated_at is provenance, not historical availability.

The matrix fingerprint is SHA-256 of sorted-key, compact UTF-8 JSON of every
semantic persisted field: canonical game/team metadata, versions, game flags,
all 118 team features, both upstream fingerprints, and both target values.
Kickoff is normalized to a UTC ISO timestamp. Rolling doubles normalize to Python
float (including signed-zero normalization). Database row identity and all update,
recording, and observation timestamps are excluded. Kickoff is included because
the scheduled instant is semantic. Actual feature corrections change the hash
even when the upstream fingerprint remains unchanged.

All mutable persisted values, including provenance, are compared with null-safe
`IS DISTINCT FROM` guards. Unchanged reruns preserve updated_at. Changes to source
pregame publication timestamps update stored provenance; incidental canonical
game/result timestamp touches have no effect. The fingerprint alone is not an
update guard.

Each season uses one repeatable-read transaction. Failure rolls back that season;
earlier completed seasons remain committed. Concurrent write conflicts may require
a rerun. The default requested batch is 500. At 136 bound fields per row, physical
batches cap at 441 rows (59,976 parameters) to stay below PostgreSQL's limit.
The publisher does not delete existing rows when a game later becomes unsupported;
the validator reports unexpected rows in requested seasons.

## Independent validation

The read-only validator compares stored rows directly against source games and
pregame pairs, without calling the matrix row builder. It independently checks
every copied context/rolling value, game metadata, source orientation/version and
kickoff, final label arithmetic, scheduled null labels, provenance timestamps,
missing/extra rows, and duplicates. Hash serialization is shared as a contract;
the other comparisons are independent. It exits with status 1 on violations and
prints counts plus MAX(updated_at) to verify no-op reruns.

## Manual database commands

Review the database revision and migration SQL:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\Activate.ps1
python -m alembic current
python -m alembic heads
python -m alembic upgrade 7fb07a7b6017:a3a6377a19d8 --sql > migration_0011.sql
Get-Content .\migration_0011.sql
```

After reviewing and confirming the intended database is at 7fb07a7b6017:

```powershell
python -m alembic upgrade a3a6377a19d8
python -m alembic current
python scripts/modeling/publish_game_model_matrix.py --seasons 2018 --batch-size 500
python scripts/modeling/validate_game_model_matrix.py --seasons 2018
```

Record the row count and MAX(updated_at), then run the no-op check:

```powershell
python scripts/modeling/publish_game_model_matrix.py --seasons 2018 --batch-size 500
python scripts/modeling/validate_game_model_matrix.py --seasons 2018
```

Expect Rows changed: 0, zero invariant violations, and unchanged matrix count and
MAX(updated_at). For validated all-final 2018–2025 targets, expect 2,227 targets,
2,227 matrix rows, 2,227 labeled rows, and zero unlabeled rows. Scheduled targets
add unlabeled rows with the identical predictor contract.
