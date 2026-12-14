"""Read-only pinned RAW/source context; no PlayerStore construction or identity writes."""

from contextlib import contextmanager
from math import copysign

from psycopg import ServerCursor
from sqlalchemy import String, bindparam, text

from nfl_quant.ingestion.nflverse.depth_chart_contract import adapt_depth_chart
from nfl_quant.ingestion.nflverse.player_stats_contract import (
    adapt_player_stats,
    aware,
    semantic_hash,
)

RUN_SQL = text("""
SELECT r.*, s.source_code FROM meta.ingestion_run r
JOIN meta.source s ON s.source_id = r.source_id WHERE r.ingestion_run_id = :run_id
""")
ROWS_SQL = text("""
SELECT r.*, o.ingestion_run_id AS observation_run_id, o.observed_at
FROM raw.nflverse_player_stats_weekly_observation o
JOIN raw.nflverse_player_stats_weekly r USING (raw_player_stats_id)
WHERE o.ingestion_run_id = :run_id ORDER BY r.raw_player_stats_id
""")
MAPPINGS_SQL = text(
    "SELECT namespace, external_id, player_id FROM core.player_external_id "
    "ORDER BY namespace, external_id"
)
PLAYERS_SQL = text("SELECT player_id FROM core.player ORDER BY player_id")
GAMES_SQL = text("""
SELECT e.external_id, g.game_id, g.season, g.week, g.season_phase,
       g.kickoff_at, g.home_team_id, g.away_team_id
FROM core.game_external_id e JOIN core.game g ON g.game_id = e.game_id
WHERE e.source_id = :source_id AND e.external_id IN :game_ids
""").bindparams(bindparam("game_ids", expanding=True))
TEAMS_SQL = text("""
SELECT external_id, team_id, valid_from, valid_to FROM core.team_external_id
WHERE source_id = :source_id ORDER BY external_id, team_id
""")


def depth_sql(era):
    # Era is an internal constant; identifiers are not operator-supplied SQL.
    return text(f"""
    SELECT d.*, r.parameters AS run_parameters, r.finished_at AS run_finished_at,
           '{era}' AS era
    FROM raw.nflverse_depth_chart_{era} d
    JOIN meta.ingestion_run r ON r.ingestion_run_id = d.ingestion_run_id
    WHERE d.source_id = :source_id AND r.source_id = d.source_id
      AND r.dataset_name = 'depth_charts' AND r.status = 'succeeded'
      AND r.finished_at IS NOT NULL
      AND (d.gsis_id IN :gsis_ids OR d.espn_id IN :espn_ids)
    ORDER BY d.raw_depth_chart_id
    """).bindparams(
        bindparam("gsis_ids", type_=String(), expanding=True),
        bindparam("espn_ids", type_=String(), expanding=True),
    )


DEPTH_SQL = (depth_sql("weekly"), depth_sql("snapshot"))


def positive(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def selections_checked(selections):
    if not isinstance(selections, (list, tuple)) or not selections:
        raise ValueError("Explicit season/run selections are required")
    result = []
    for item in selections:
        if set(item) != {"season", "ingestion_run_id"}:
            raise ValueError("Selection requires exactly season and ingestion_run_id")
        season = positive(item["season"], "season")
        if not 1920 <= season <= 32767:
            raise ValueError("Invalid season")
        result.append(
            dict(season=season, ingestion_run_id=positive(item["ingestion_run_id"], "run"))
        )
    if len({r["season"] for r in result}) != len(result):
        raise ValueError("Select exactly one run per season")
    return sorted(result, key=lambda r: (r["season"], r["ingestion_run_id"]))


def run_seasons(parameters):
    if not isinstance(parameters, dict) or not isinstance(parameters.get("seasons"), list):
        raise ValueError("Ingestion parameters must contain seasons")
    seasons = parameters["seasons"]
    if not seasons or any(
        isinstance(s, bool) or not isinstance(s, int) or not 1920 <= s <= 32767 for s in seasons
    ):
        raise ValueError("Invalid ingestion parameter seasons")
    if len(set(seasons)) != len(seasons):
        raise ValueError("Duplicate ingestion parameter seasons")
    return seasons


def verify_player_stats_raw(row):
    """Verify projections/hash; return whether known JSONB signed-zero loss was used.

    Compatibility proves semantic hash equivalence, not original physical JSON bytes.
    Neither the recovered payload nor the stored hash is changed.
    """
    rebuilt = adapt_player_stats(
        row["raw_payload"],
        source_partition_season=row["source_partition_season"],
        observed_at=row["first_observed_at"],
    )
    error = "RAW payload/projection/hash integrity mismatch"
    if any(row[key] != value for key, value in rebuilt.items() if key != "source_record_hash"):
        raise ValueError(error)
    if rebuilt["source_record_hash"] == row["source_record_hash"]:
        return False
    payload = row["raw_payload"]
    racr = payload.get("racr")
    if type(racr) is float and racr == 0.0 and copysign(1.0, racr) == 1.0:
        restored = dict(payload, racr=-0.0)
        if semantic_hash(restored, row["source_partition_season"]) == row["source_record_hash"]:
            return True
    raise ValueError(error)


_DEPTH_BATCH_SIZE = 2000


def _close_depth_result(result, cursor, primary=None):
    errors = []
    if cursor is not None:
        try:
            # Public DBAPI close: SQLAlchemy's automatic close can suppress errors.
            cursor.close()
        except BaseException as exc:
            errors.append(exc)
    try:
        result.close()
    except BaseException as exc:
        errors.append(exc)
    try:
        if result.closed is not True or (cursor is not None and cursor.closed is not True):
            raise ValueError("Depth result local closure could not be verified")
    except BaseException as exc:
        errors.append(exc)
    if primary is not None:
        for error in errors:
            primary.add_note(f"Depth result cleanup failed ({type(error).__name__})")
    elif errors:
        for error in errors[1:]:
            errors[0].add_note(f"Additional depth cleanup failure ({type(error).__name__})")
        raise errors[0]


@contextmanager
def _depth_result(connection, statement, parameters):
    result = connection.execute(
        statement,
        parameters,
        execution_options={"stream_results": True, "max_row_buffer": _DEPTH_BATCH_SIZE},
    )
    cursor = None
    try:
        cursor = result.cursor
        if (
            not isinstance(cursor, ServerCursor)
            or not isinstance(cursor.name, str)
            or not cursor.name
            or cursor.withhold is not False
            or cursor.closed is not False
        ):
            raise ValueError("Initial depth retrieval requires an open named psycopg server cursor")
        yield result.mappings()
        # An automatic close may have swallowed a DBAPI error during exhaustion.
        if result.cursor is None and cursor.closed is not True:
            raise ValueError("Depth cursor automatic closure failed")
    except BaseException as exc:
        _close_depth_result(result, cursor, exc)
        raise
    else:
        _close_depth_result(result, cursor)


def _retain_depth_rows(connection, statement, parameters, evidence, direct_espn=None):
    with _depth_result(connection, statement, parameters) as result:
        while True:
            batch = result.fetchmany(_DEPTH_BATCH_SIZE)
            if len(batch) > _DEPTH_BATCH_SIZE:
                raise ValueError("Initial depth retrieval exceeded the fixed batch bound")
            if not batch:
                break
            for row in batch:
                key = (row["era"], row["raw_depth_chart_id"])
                if direct_espn is not None:
                    if row["espn_id"] is not None:
                        direct_espn.add(row["espn_id"])
                elif key in evidence and dict(evidence[key]) != dict(row):
                    raise ValueError("Depth-chart evidence changed during discovery")
                evidence[key] = row
            del batch


def _load_depth_crosswalk(connection, source_id, gsis_ids):
    dialect = getattr(connection, "dialect", None)
    if (
        getattr(dialect, "name", None) != "postgresql"
        or getattr(dialect, "driver", None) != "psycopg"
        or getattr(dialect, "supports_server_side_cursors", None) is not True
    ):
        raise ValueError("Initial depth streaming requires PostgreSQL with psycopg server cursors")
    evidence, direct_espn = {}, set()
    for statement in DEPTH_SQL:
        _retain_depth_rows(
            connection,
            statement,
            dict(source_id=source_id, gsis_ids=gsis_ids, espn_ids=[]),
            evidence,
            direct_espn,
        )
    espn_ids = sorted(direct_espn)
    for statement in DEPTH_SQL:
        _retain_depth_rows(
            connection,
            statement,
            dict(source_id=source_id, gsis_ids=gsis_ids, espn_ids=espn_ids),
            evidence,
        )
    crosswalk = []
    for key in sorted(evidence):
        row = evidence[key]
        if row["source_partition_season"] not in run_seasons(row["run_parameters"]):
            raise ValueError("Depth-chart source/run season mismatch")
        aware(row["run_finished_at"])
        rebuilt = adapt_depth_chart(
            row["raw_payload"],
            source_partition_season=row["source_partition_season"],
            observed_at=row["observed_at"],
        )
        for key in ("source_record_hash", "gsis_id", "espn_id"):
            if row[key] != rebuilt[key]:
                raise ValueError("Depth-chart crosswalk integrity mismatch")
        crosswalk.append(
            {
                k: row[k]
                for k in (
                    "era",
                    "raw_depth_chart_id",
                    "source_partition_season",
                    "source_record_hash",
                    "ingestion_run_id",
                    "gsis_id",
                    "espn_id",
                )
            }
        )
    return crosswalk


def load_inputs(connection, source_id, selections):
    """Verify complete run membership, then select explicit season slices."""
    positive(source_id, "source_id")
    selections = selections_checked(selections)
    runs, rows, loaded = [], [], {}
    compatible_ids = set()
    for selection in selections:
        run_id, season = selection["ingestion_run_id"], selection["season"]
        if run_id not in loaded:
            run = connection.execute(RUN_SQL, dict(run_id=run_id)).mappings().one_or_none()
            if (
                run is None
                or run["source_id"] != source_id
                or run["source_code"] != "nflverse"
                or run["dataset_name"] != "player_stats_weekly"
                or run["status"] != "succeeded"
            ):
                raise ValueError("Selected run is not a successful compatible NFLverse snapshot")
            finished, started = aware(run["finished_at"]), aware(run["started_at"])
            if finished < started:
                raise ValueError("Invalid source run clocks")
            partitions = run_seasons(run["parameters"])
            all_rows = connection.execute(ROWS_SQL, dict(run_id=run_id)).mappings().all()
            if positive(run["records_extracted"], "records_extracted") != len(all_rows):
                raise ValueError("Incomplete observation membership for successful run")
            seen = set()
            for row in all_rows:
                if (
                    row["source_id"] != source_id
                    or row["observation_run_id"] != run_id
                    or row["source_partition_season"] not in partitions
                ):
                    raise ValueError("Invalid source observation provenance")
                aware(row["observed_at"])
                if verify_player_stats_raw(row):
                    compatible_ids.add(row["raw_player_stats_id"])
                grain = (
                    row["source_partition_season"],
                    row["source_game_id"],
                    row["source_player_id"],
                )
                if grain in seen:
                    raise ValueError("Duplicate player/game identity in pinned snapshot")
                seen.add(grain)
            if {r["source_partition_season"] for r in all_rows} != set(partitions):
                raise ValueError("Missing season observation slice")
            loaded[run_id] = (partitions, all_rows)
            runs.append(
                {
                    k: run[k]
                    for k in (
                        "ingestion_run_id",
                        "source_id",
                        "dataset_name",
                        "status",
                        "started_at",
                        "finished_at",
                        "records_extracted",
                    )
                }
            )
            # Only the existing season selection is relevant; never export arbitrary run settings.
            runs[-1]["parameters"] = {"seasons": sorted(partitions)}
        partitions, all_rows = loaded[run_id]
        if season not in partitions:
            raise ValueError("Selected season is absent from run parameters")
        rows.extend(dict(r) for r in all_rows if r["source_partition_season"] == season)
    mappings = [dict(r) for r in connection.execute(MAPPINGS_SQL).mappings().all()]
    players = [r["player_id"] for r in connection.execute(PLAYERS_SQL).mappings().all()]
    gsis_ids = sorted({r["source_player_id"] for r in rows if r["source_player_id"] is not None})
    crosswalk = _load_depth_crosswalk(connection, source_id, gsis_ids)
    games = [
        dict(r)
        for r in connection.execute(
            GAMES_SQL,
            dict(source_id=source_id, game_ids=sorted({r["source_game_id"] for r in rows})),
        )
        .mappings()
        .all()
    ]
    teams = [
        dict(r) for r in connection.execute(TEAMS_SQL, dict(source_id=source_id)).mappings().all()
    ]
    return dict(
        source_id=source_id,
        selections=selections,
        runs=runs,
        rows=rows,
        mappings=mappings,
        players=players,
        crosswalk=crosswalk,
        games=games,
        teams=teams,
        signed_zero_compatibility_rows=sum(
            r["raw_player_stats_id"] in compatible_ids for r in rows
        ),
    )
