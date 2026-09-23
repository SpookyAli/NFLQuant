# Team Game PBP Feature Foundation V1

`features.team_game_pbp` contains completed-game summaries derived exclusively
from `core.play_event` and `core.game`. It must not be used to predict the game
it summarizes. A future pregame layer must use prior games and address historical
source availability. No `available_at` is inferred here.

The feature version is defined once in application code as
`TEAM_GAME_PBP_FEATURE_VERSION = "pbp_v1"`.

## Exact formulas

For each team's offense, let E be events with `is_deleted = false`, both teams
non-null, `play_type` in (`pass`, `run`), and non-null EPA. Let N = |E|.
Other event types, including kneels and spikes, do not enter these denominators.

| Metric | Formula |
| --- | --- |
| Plays | N |
| EPA total / per play | sum(EPA) / sum(EPA) divided by N; both null if N = 0 |
| Successes / rate | count(EPA > 0) / count(EPA > 0) divided by N |
| Explosives / rate | count(pass yards >= 20 or run yards >= 10) / count divided by N; null yards are not explosive |
| Dropbacks D | count(qb_dropback is True) in E |
| Designed rushes R | count(play_type = run and qb_scramble is not True) in E |
| Dropback rate | D / (D + R) |
| Neutral plays | count of E with quarter <= 3 and non-null offensive score differential in [-7, 7] |
| Neutral dropbacks / designed rushes | Same definitions within the neutral subset |
| Neutral dropback rate | neutral D / (neutral D + neutral R) |
| Drives | distinct non-null drive_number count in E |
| Plays per drive | N / drives |

All zero-denominator rates/averages are null, and empty counts are zero.
Success is an NFLQuant definition using source-derived EPA, not the semantics of
an imported NFLverse success field. EPA is not recalibrated. The explicit run and
scramble flags determine designed rushes; no additional classification is inferred.

For the clock interval, sort one team's eligible plays by event_sequence and
compare consecutive entries. Include previous clock minus current clock only
when both drives are non-null and equal, quarters match, both clocks exist, and
the previous clock is at least the current clock. Include zero differences.
Store the mean valid difference, or null if there are no valid pairs. This is
observed **game-clock seconds**, not wall-clock time. Ineligible events between
eligible events do not break adjacency in this eligible sequence.

Defense uses the exact same formulas on E where defense_team_id is the team.
EPA allowed retains the offense's EPA sign; it is not negated. Neutral situations
retain the offense's score perspective.

## Provenance and publication

Both team rows share provenance over every current event for the game, including
structural and deleted events: count, maximum observed_at, and SHA-256 of compact
UTF-8 JSON `[[event_sequence, source_record_hash], ...]` sorted by event_sequence.
The fingerprint is not a historical availability timestamp.

Only games marked `final` with at least one canonical event are published. Games
without events cannot supply source_max_observed_at and produce no feature rows.
A game containing only ineligible events still produces two rows with zero counts
and null averages. All non-null participant IDs must belong to the game and
possession and defense must differ; null structural participants remain valid.

Each season uses one repeatable-read transaction. Events stream through a server
cursor and are grouped one game at a time; feature rows accumulate into batches
(default 500). Batches are capped below PostgreSQL's bind-parameter limit. A failed
season rolls back, while earlier completed seasons remain committed. Concurrent
write conflicts can require a rerun after the other publisher finishes.

Upserts use (game_id, team_id, feature_version). Every mutable metric, perspective
field, and provenance field is compared with `IS DISTINCT FROM`; unchanged rows
retain updated_at. Publication does not remove older feature rows if a game's
status later changes or its events disappear.

## Manual validation

From PowerShell, review the revision and offline SQL first:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\Activate.ps1
python -m alembic current
python -m alembic heads
python -m alembic upgrade d50f1203018f:68f7f5074e64 --sql > migration_0009.sql
Get-Content .\migration_0009.sql
```

With the intended database configured and its revision confirmed at d50f1203018f:

```powershell
python -m alembic upgrade 68f7f5074e64
python -m alembic current
python scripts/features/publish_team_game_pbp_features.py --seasons 2018 --batch-size 500
```

Record these values in your SQL client after the first publication:

```sql
SELECT count(*) AS feature_rows, max(f.updated_at) AS latest_update
FROM features.team_game_pbp AS f
JOIN core.game AS g ON g.game_id = f.game_id
WHERE g.season = 2018 AND f.feature_version = 'pbp_v1';
```

Then run the identical publication again:

```powershell
python scripts/features/publish_team_game_pbp_features.py --seasons 2018 --batch-size 500
```

Expect identical games/feature-row counts and `Rows changed: 0`. Repeat the SQL
query and verify both the physical row count and maximum updated_at are unchanged.
With the validated full 2018–2025 final-game corpus, expected totals are 2,227
games and 4,454 feature rows; actual counts depend on canonical game status/data.
