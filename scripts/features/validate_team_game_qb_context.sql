-- Read-only manual diagnostics. Run in a SQL client connected to NFLQuant.
BEGIN TRANSACTION READ ONLY;

-- Expose absent partitions, which do not appear in raw-only GROUP BY reports.
WITH targets AS (
    SELECT season, count(*) * 2 AS expected_feature_rows FROM core.game
    WHERE game_status IN ('final', 'scheduled') AND kickoff_at IS NOT NULL
      AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
      AND home_team_id <> away_team_id
    GROUP BY season
), raw_counts AS (
    SELECT 'weekly' AS era, source_partition_season AS season, count(*) AS raw_rows
    FROM raw.nflverse_depth_chart_weekly r JOIN meta.source s USING (source_id)
    WHERE s.source_code = 'nflverse' GROUP BY source_partition_season
    UNION ALL
    SELECT 'snapshot', source_partition_season, count(*)
    FROM raw.nflverse_depth_chart_snapshot r JOIN meta.source s USING (source_id)
    WHERE s.source_code = 'nflverse' GROUP BY source_partition_season
)
SELECT t.season, t.expected_feature_rows, coalesce(r.raw_rows, 0) AS raw_partition_rows
FROM targets t LEFT JOIN raw_counts r ON r.season = t.season
    AND r.era = CASE WHEN t.season <= 2024 THEN 'weekly' ELSE 'snapshot' END
ORDER BY t.season;

SELECT 'weekly' AS source_era, source_partition_season, count(*) AS raw_versions
FROM raw.nflverse_depth_chart_weekly GROUP BY source_partition_season
UNION ALL
SELECT 'snapshot', source_partition_season, count(*)
FROM raw.nflverse_depth_chart_snapshot GROUP BY source_partition_season
ORDER BY source_era, source_partition_season;

SELECT count(*) AS canonical_players FROM core.player;
SELECT namespace, count(*) AS external_ids, count(DISTINCT player_id) AS players
FROM core.player_external_id GROUP BY namespace ORDER BY namespace;

SELECT g.season, f.source_era, f.qb1_resolution_status, count(*) AS rows
FROM features.team_game_qb_context f JOIN core.game g USING (game_id)
WHERE f.feature_version = 'qb_starter_context_v1'
GROUP BY g.season, f.source_era, f.qb1_resolution_status
ORDER BY g.season, f.source_era, f.qb1_resolution_status;

SELECT g.season, count(*) AS feature_rows,
       count(*) FILTER (WHERE qb1_resolution_status = 'resolved') AS resolved,
       count(*) FILTER (WHERE qb1_resolution_status = 'missing') AS missing,
       count(*) FILTER (WHERE qb1_resolution_status = 'ambiguous') AS ambiguous,
       count(*) FILTER (WHERE qb1_resolution_status = 'resolved')::float
           / NULLIF(count(*), 0) AS resolution_rate,
       max(f.updated_at) AS max_updated_at
FROM features.team_game_qb_context f JOIN core.game g USING (game_id)
WHERE f.feature_version = 'qb_starter_context_v1'
GROUP BY g.season ORDER BY g.season;

-- Both violation queries should return zero rows.
SELECT game_id, team_id, source_snapshot_at, target_kickoff_at
FROM features.team_game_qb_context
WHERE source_snapshot_at >= target_kickoff_at;

SELECT game_id, team_id, feature_version, count(*)
FROM features.team_game_qb_context
GROUP BY game_id, team_id, feature_version HAVING count(*) <> 1;

-- Record before and after identical ingestion/publication. The validator baseline
-- additionally compares every row's values and updated_at, not only this maximum.
SELECT max(updated_at) FROM features.team_game_qb_context
WHERE feature_version = 'qb_starter_context_v1';

SELECT ingestion_run_id, status, parameters, records_extracted, records_inserted, error_message
FROM meta.ingestion_run WHERE dataset_name = 'depth_charts'
ORDER BY ingestion_run_id DESC LIMIT 10;
ROLLBACK;
