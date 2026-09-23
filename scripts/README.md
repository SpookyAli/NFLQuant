# Repository scripts

Run these entry points from the repository root with the project environment
activated and configured. The directories organize standalone scripts; they are
not Python packages. Existing CLI arguments remain unchanged.

| Directory | Purpose | Canonical example |
| --- | --- | --- |
| `diagnostics/` | Inspect source data and check coverage. | `python scripts/diagnostics/check_core_team_coverage.py` |
| `ingestion/` | Ingest NFLverse source records into raw storage. | `python scripts/ingestion/ingest_nflverse_schedules.py --seasons 2018` |
| `core/` | Publish canonical games and plays; synchronize teams and venues. | `python scripts/core/publish_core_games.py --seasons 2018` |
| `features/` | Publish and validate team, player, venue, and travel context features. | `python scripts/features/publish_team_game_rest_context.py --seasons 2018 --batch-size 1000` |
| `modeling/` | Publish and validate model matrices; run baselines and ablations. | `python scripts/modeling/publish_game_model_matrix.py --seasons 2018 --batch-size 500` |

SQL validators stay beside their corresponding Python validators in `features/`.
See the milestone documents in `docs/` for prerequisites and full workflows.
