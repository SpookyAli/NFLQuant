-- Read-only independent reconstruction of history membership/counts/provenance.
-- Bind season, feature_version, and source_feature_version via SQLAlchemy.
WITH targets AS (
    SELECT g.game_id, g.season, g.kickoff_at,
        p.team_id, p.opponent_team_id, p.is_home
    FROM core.game AS g
    CROSS JOIN LATERAL (
        VALUES (g.home_team_id, g.away_team_id, true),
               (g.away_team_id, g.home_team_id, false)
    ) AS p(team_id, opponent_team_id, is_home)
    WHERE g.season = :season AND g.game_status IN ('final', 'scheduled')
        AND g.kickoff_at IS NOT NULL
        AND g.home_team_id IS NOT NULL AND g.away_team_id IS NOT NULL
        AND g.home_team_id <> g.away_team_id
), history AS (
    SELECT t.game_id AS target_game_id, t.team_id, t.season AS target_season,
        h.game_id, h.season, h.kickoff_at, f.updated_at, f.source_fingerprint,
        row_number() OVER (
            PARTITION BY t.game_id, t.team_id
            ORDER BY h.kickoff_at DESC, h.game_id DESC
        ) AS recent_rank
    FROM targets AS t
    JOIN features.team_game_pbp AS f
        ON f.team_id = t.team_id AND f.feature_version = :source_feature_version
    JOIN core.game AS h ON h.game_id = f.game_id
    WHERE h.game_status = 'final' AND h.kickoff_at < t.kickoff_at
        AND h.game_id <> t.game_id
), history_counts AS (
    SELECT target_game_id, team_id, count(*) AS history_games_prior,
        count(*) FILTER (WHERE season = target_season) AS season_games_prior,
        count(*) FILTER (WHERE recent_rank <= 3) AS l3_games,
        count(*) FILTER (WHERE recent_rank <= 5) AS l5_games
    FROM history GROUP BY target_game_id, team_id
), provenance AS (
    SELECT target_game_id, team_id, count(*) AS source_history_rows,
        max(updated_at) AS source_max_updated_at,
        '[' || string_agg(
            '[' || game_id::text || ',"' || source_fingerprint || '"]',
            ',' ORDER BY kickoff_at, game_id
        ) || ']' AS fingerprint_input
    FROM history
    WHERE recent_rank <= 5 OR season = target_season
    GROUP BY target_game_id, team_id
), expected AS (
    SELECT t.*, coalesce(c.history_games_prior, 0) AS history_games_prior,
        coalesce(c.season_games_prior, 0) AS season_games_prior,
        coalesce(c.l3_games, 0) AS l3_games, coalesce(c.l5_games, 0) AS l5_games,
        coalesce(p.source_history_rows, 0) AS source_history_rows,
        p.source_max_updated_at,
        encode(sha256(convert_to(coalesce(p.fingerprint_input, '[]'), 'UTF8')), 'hex')
            AS source_fingerprint
    FROM targets AS t
    LEFT JOIN history_counts AS c ON c.target_game_id = t.game_id AND c.team_id = t.team_id
    LEFT JOIN provenance AS p ON p.target_game_id = t.game_id AND p.team_id = t.team_id
), stored AS (
    SELECT f.* FROM features.team_game_pregame_pbp AS f
    JOIN core.game AS g ON g.game_id = f.game_id
    WHERE g.season = :season AND f.feature_version = :feature_version
)
SELECT coalesce(e.game_id, s.game_id) AS game_id,
    coalesce(e.team_id, s.team_id) AS team_id,
    CASE WHEN s.game_id IS NULL THEN 'missing target perspective'
         WHEN e.game_id IS NULL THEN 'unexpected target perspective'
         ELSE 'target metadata, window counts, or history provenance mismatch'
    END AS violation
FROM expected AS e
FULL OUTER JOIN stored AS s ON s.game_id = e.game_id AND s.team_id = e.team_id
WHERE e.game_id IS NULL OR s.game_id IS NULL
    OR s.opponent_team_id IS DISTINCT FROM e.opponent_team_id
    OR s.is_home IS DISTINCT FROM e.is_home
    OR s.target_kickoff_at IS DISTINCT FROM e.kickoff_at
    OR s.source_feature_version IS DISTINCT FROM :source_feature_version
    OR s.history_games_prior IS DISTINCT FROM e.history_games_prior
    OR s.season_games_prior IS DISTINCT FROM e.season_games_prior
    OR s.l3_games IS DISTINCT FROM e.l3_games
    OR s.l5_games IS DISTINCT FROM e.l5_games
    OR s.season_games IS DISTINCT FROM e.season_games_prior
    OR s.source_history_rows IS DISTINCT FROM e.source_history_rows
    OR s.source_max_updated_at IS DISTINCT FROM e.source_max_updated_at
    OR s.source_fingerprint IS DISTINCT FROM e.source_fingerprint
ORDER BY game_id, team_id;
