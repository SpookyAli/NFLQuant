# Pregame Rolling PBP Features V1

The grain is one team entering one target game, uniquely identified by
`(game_id, team_id, feature_version)`. Each valid target produces a home row and
an away row, including cold starts and scheduled games. The application version
is `TEAM_GAME_PREGAME_PBP_FEATURE_VERSION`; the source version is imported from
the existing `TEAM_GAME_PBP_FEATURE_VERSION` constant.

## Temporal meaning and limitations

Targets are canonical `final` or `scheduled` games in requested seasons with a
non-null kickoff and distinct, non-null participants. History comes exclusively
from `features.team_game_pbp` joined to `core.game`, with the foundation version
and final source status. It must satisfy **history kickoff < target kickoff**.
Equal kickoffs and the target game's own ID are excluded. Week numbers do not
determine history membership. Target-game results, scores, labels, markets, and
outcomes are **not inputs**. No raw data or canonical play-event query is used.

This is **game-order Point-in-Time safe**, not source-revision Point-in-Time safe.
The foundation reflects the currently observed reconstructed NFLverse backfill.
We do not know when every historical revision became available. No `available_at`
is invented, and `source_max_updated_at` must not be treated as availability.
Late source corrections can change previously generated historical features.

## Windows

History is ordered ascending by `(kickoff_at, game_id)`. L3 and L5 take the last
three/five qualifying team games, crossing season boundaries when necessary.
They use all available games if fewer exist. SEASON takes all qualifying prior
games in the **target's season**, including postseason when present. It never
crosses season boundaries. All three use the same strict kickoff cutoff.

`history_games_prior` counts all qualifying prior team games, even ones outside
the three windows. `season_games_prior` equals `season_games`. L3/L5/SEASON counts
record actual games used, allowing consumers to distinguish incomplete windows.

## Formulas

For each window H, let G = len(H). All sums below are over H. Source counters are
the completed-game foundation's eligible-play counts. Rates are reconstructed
from counts/totals, never by averaging stored per-game rates.

| Output | Formula |
| --- | --- |
| offense_epa_per_play | sum(non-null offense_epa_total) / sum(offense_plays) |
| offense_success_rate | sum(offense_successes) / sum(offense_plays) |
| offense_explosive_rate | sum(offense_explosive_plays) / sum(offense_plays) |
| offense_dropback_rate | sum(offense_dropbacks) / sum(offense_dropbacks + offense_designed_rushes) |
| neutral_dropback_rate | sum(neutral_dropbacks) / sum(neutral_dropbacks + neutral_designed_rushes) |
| offense_plays_per_drive | sum(offense_plays) / sum(offense_drives) |
| offense_plays_per_game | sum(offense_plays) / G |
| offense_drives_per_game | sum(offense_drives) / G |
| defense_epa_allowed_per_play | sum(non-null defense_epa_allowed_total) / sum(defense_plays) |
| defense_success_rate_allowed | sum(defense_successes_allowed) / sum(defense_plays) |
| defense_explosive_rate_allowed | sum(defense_explosive_plays_allowed) / sum(defense_plays) |
| defense_dropback_rate_faced | sum(defense_dropbacks_faced) / sum(defense_dropbacks_faced + defense_designed_rushes_faced) |
| neutral_dropback_rate_faced | sum(neutral_dropbacks_faced) / sum(neutral_dropbacks_faced + neutral_designed_rushes_faced) |
| defense_plays_per_drive_allowed | sum(defense_plays) / sum(defense_drives_faced) |
| defense_plays_per_game | sum(defense_plays) / G |
| defense_drives_faced_per_game | sum(defense_drives_faced) / G |

All zero denominators produce null. Positive play counts with null EPA totals
raise a descriptive ValueError; missing EPA is never imputed to zero for those
games. Nonnegative integer counts, finite analytics, and basic count consistency
are validated before aggregation. EPA retains the source sign and calibration.

Both clock metrics are **unweighted arithmetic means of non-null game-level
clock means**. No valid-interval counts exist in the foundation, so these cannot
be interval-weighted. They are not weighted by play volume either. All-null
clock values produce null. The underlying measure is game-clock seconds, not
wall-clock time.

With no history, both target rows still exist: all history/window counts are
zero, all rolling metrics are null, source_max_updated_at is null, and the
fingerprint is SHA-256 of the UTF-8 bytes `[]`. A nonempty window with zero plays
has zero plays/game but null play-denominated rates.

## Provenance

Use the deduplicated union of L5 and SEASON (L3 is already a subset of L5).
`source_history_rows` counts this union, which may be smaller than
history_games_prior. source_max_updated_at is the maximum foundation updated_at
in that union. It describes the **current reconstructed source state**.

The fingerprint is SHA-256 of compact UTF-8 JSON
`[[game_id, source_fingerprint], ...]`, ordered by `(kickoff_at, game_id)`.
Database-generated feature row IDs are excluded. A source row occurring in both
windows contributes only once. Metadata and calculated fields are also compared
on upsert, so an unchanged hash does not suppress a changed metric or kickoff.

## Publication architecture

For each requested target season: load targets once, collect their teams, and
load all final foundation history for those teams strictly before the maximum
target kickoff in one query. History is intentionally not restricted to requested
seasons. Per-team ordered lists use bisect_left on kickoff keys for target-specific
cutoffs. There are no per-target database queries. The small foundation corpus
is held in memory for one target season; play events are never loaded.

Each season uses a repeatable-read transaction. Failure rolls that season back;
earlier successful seasons remain committed. Concurrent write conflicts can
require a rerun. Output is batch-upserted (default 500, capped below PostgreSQL's
bind-parameter limit). Every mutable target, calculated, and provenance value
uses a null-safe comparison, preserving updated_at for identical reruns.

Publication does not automatically delete older feature rows when a game becomes
an invalid target. The validator reports unexpected perspectives in requested
seasons. Re-run affected target seasons after source or schedule corrections.

## Manual migration/publication validation

Review with the intended database configured; `current` reads its revision while
`--sql` only renders the migration:

```powershell
Set-Location D:\PycharmProjects\NFLQuant
.\.venv\Scripts\Activate.ps1
python -m alembic current
python -m alembic heads
python -m alembic upgrade 68f7f5074e64:7fb07a7b6017 --sql > migration_0010.sql
Get-Content .\migration_0010.sql
```

After review and confirmation that the database is at 68f7f5074e64:

```powershell
python -m alembic upgrade 7fb07a7b6017
python -m alembic current
python scripts/features/publish_team_game_pregame_pbp_features.py --seasons 2018 --batch-size 500
python scripts/features/validate_team_game_pregame_pbp_features.py --seasons 2018
```

The validator executes a read-only transaction. Independent SQL reconstructs
strict prior-game membership, L3/L5/SEASON counts, the provenance union, maximum
source updated_at, and SHA-256. It checks both perspectives, target metadata,
missing/extra rows, counts, and fingerprints. It reports the physical row count
and MAX(updated_at). Expect **0 invariant violations** and exit status zero.
It checks temporal provenance and grain, not an independent recalculation of
all 54 numeric values; formula correctness is covered by unit tests.

Record its counts/timestamps, then repeat:

```powershell
python scripts/features/publish_team_game_pregame_pbp_features.py --seasons 2018 --batch-size 500
python scripts/features/validate_team_game_pregame_pbp_features.py --seasons 2018
```

Expect `Rows changed: 0`, identical target/feature counts, unchanged physical
count and MAX(updated_at), and zero invariant violations. For all validated
2018–2025 canonical targets, expected scale is 2,227 games and 4,454 rows;
additional scheduled targets would increase those totals.
