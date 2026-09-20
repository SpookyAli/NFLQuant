"""Bulk source reads and season-atomic null-safe QB1 feature persistence."""

from sqlalchemy import text

from nfl_quant.core.teams.repository import get_source_id
from nfl_quant.features.team_game_qb_context.definitions import FEATURE_FIELDS, QB_CONTEXT_VERSION
from nfl_quant.features.team_game_qb_context.sources import prepare_sources


def count_raw_partition_rows(connection, season):
    """Count the requested source partition before revision/as-of/candidate filtering."""
    era = "weekly" if season <= 2024 else "snapshot"
    return connection.execute(
        text(f"""
        SELECT COUNT(*) FROM raw.nflverse_depth_chart_{era} r
        JOIN meta.source s ON s.source_id = r.source_id
        WHERE s.source_code = 'nflverse' AND r.source_partition_season = :season
    """),
        {"season": season},
    ).scalar_one()


def load_inputs(connection, season):
    """Include earlier corpus games, not merely requested publication seasons."""
    source_id = get_source_id(connection, "nflverse")
    games = list(
        connection.execute(
            text("""
        SELECT game_id, season, week, season_phase, round_code, kickoff_at,
               home_team_id, away_team_id, game_status FROM core.game
        WHERE game_status IN ('final', 'scheduled') AND kickoff_at IS NOT NULL
          AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
          AND home_team_id <> away_team_id
          AND kickoff_at <= (SELECT MAX(kickoff_at) FROM core.game WHERE season = :season)
        ORDER BY kickoff_at, game_id
    """),
            {"season": season},
        )
        .mappings()
        .all()
    )
    if not games:
        return [], [], set()
    params = {
        "source_id": source_id,
        "max_kickoff": max(g["kickoff_at"] for g in games),
        "max_season": max(g["season"] for g in games),
    }
    raw = []
    for era, where in (
        ("weekly", "season <= :max_season"),
        ("snapshot", "snapshot_at < :max_kickoff"),
    ):
        raw.extend(
            dict(row, source_era=era)
            for row in connection.execute(
                text(f"""
            SELECT * FROM raw.nflverse_depth_chart_{era}
            WHERE source_id = :source_id AND {where}
        """),
                params,
            ).mappings()
        )
    mappings = list(
        connection.execute(
            text("""
        SELECT source_id, external_id, team_id, valid_from, valid_to
        FROM core.team_external_id WHERE source_id = :source_id
    """),
            params,
        ).mappings()
    )
    external = list(
        connection.execute(
            text("SELECT namespace, external_id, player_id FROM core.player_external_id")
        ).mappings()
    )
    players = set(connection.execute(text("SELECT player_id FROM core.player")).scalars())
    return games, prepare_sources(raw, mappings, external, players), players


def load_stored(connection, season):
    return list(
        connection.execute(
            text("""
        SELECT f.* FROM features.team_game_qb_context f
        JOIN core.game g ON g.game_id = f.game_id
        WHERE g.season = :season AND f.feature_version = :version
        ORDER BY f.target_kickoff_at, f.game_id, f.team_id
    """),
            {"season": season, "version": QB_CONTEXT_VERSION},
        ).mappings()
    )


KEY_FIELDS = ("game_id", "team_id", "feature_version")
UPDATE_FIELDS = tuple(f for f in FEATURE_FIELDS if f not in KEY_FIELDS)
UPSERT_SQL = text(f"""
    INSERT INTO features.team_game_qb_context ({", ".join(FEATURE_FIELDS)})
    VALUES ({", ".join(":" + f for f in FEATURE_FIELDS)})
    ON CONFLICT (game_id, team_id, feature_version) DO UPDATE SET
        {", ".join(f"{f} = EXCLUDED.{f}" for f in UPDATE_FIELDS)}, updated_at = CURRENT_TIMESTAMP
    WHERE {
    " OR ".join(
        f"features.team_game_qb_context.{f} IS DISTINCT FROM EXCLUDED.{f}" for f in UPDATE_FIELDS
    )
}
""")


def upsert_rows(connection, rows):
    if len({tuple(r[f] for f in KEY_FIELDS) for r in rows}) != len(rows):
        raise ValueError("Duplicate QB context publication keys")
    return sum(
        connection.execute(UPSERT_SQL, {f: r[f] for f in FEATURE_FIELDS}).rowcount for r in rows
    )
