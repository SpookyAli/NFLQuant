"""Isolated repository contracts; fake connection never opens a database."""

from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pytest

from nfl_quant.features.team_game_elo_context import repository as repo
from nfl_quant.features.team_game_elo_context.builder import build_rows
from nfl_quant.features.team_game_elo_context.definitions import FIELDS, KEY, VERSION


class Result:
    def __init__(self, rows=(), rowcount=0):
        self.rows, self.rowcount = rows, rowcount

    def mappings(self):
        return iter(self.rows)


class Connection:
    """Model affected-row counts and timestamps, with SQL independently asserted below."""

    def __init__(self, games=(), stored=()):
        self.games = deepcopy(list(games))
        self.stored = {tuple(r[k] for k in KEY): dict(r) for r in stored}
        self.calls = []

    def execute(self, statement, params):
        self.calls.append((statement, deepcopy(params)))
        if statement is repo.LOAD_REPLAY_SQL:
            return Result(
                sorted(
                    [
                        g
                        for g in self.games
                        if params["start_season"] <= g["season"] <= params["max_season"]
                    ],
                    key=lambda g: (g["season"], g["kickoff_at"], g["game_id"]),
                )
            )
        if statement is repo.LOAD_STORED_SQL:
            return Result(
                sorted(
                    [
                        r
                        for r in self.stored.values()
                        if r["season"] in params["seasons"]
                        and r["feature_version"] == params["version"]
                    ],
                    key=lambda r: (r["target_kickoff_at"], r["game_id"], not r["is_home"]),
                )
            )
        if statement is repo.LOAD_CONFLICTS_SQL:
            return Result(
                [
                    r
                    for r in self.stored.values()
                    if r["game_id"] in params["game_ids"]
                    and r["season"] not in params["seasons"]
                    and r["feature_version"] == params["version"]
                ]
            )
        key = tuple(params[k] for k in KEY)
        if statement is repo.DELETE_SQL:
            if key in self.stored and self.stored[key]["season"] in params["seasons"]:
                del self.stored[key]
                return Result(rowcount=1)
            return Result()
        assert statement is repo.UPSERT_SQL
        semantic = {k: params[k] for k in FIELDS}
        old = self.stored.get(key)
        if old is None:
            self.stored[key] = dict(semantic, created_at="insert", updated_at="insert")
            return Result(rowcount=1)
        if old["season"] not in params["publication_seasons"]:
            return Result()
        if all(old[k] == semantic[k] for k in FIELDS):
            return Result()
        self.stored[key] = dict(semantic, created_at=old["created_at"], updated_at="update")
        return Result(rowcount=1)


def test_source_scope_left_join_and_empty_coverage(game):
    raw = game(season=2020)
    connection = Connection([raw])
    inputs = repo.load_replay_inputs(connection, [2024])
    assert inputs.games == [raw]
    assert inputs.covered_seasons == tuple(range(2018, 2025))
    statement, params = connection.calls[0]
    assert params == {"start_season": 2018, "max_season": 2024}
    sql = " ".join(str(statement).split())
    assert "LEFT JOIN core.game_result r ON r.game_id = g.game_id" in sql
    assert "WHERE g.season >= :start_season AND g.season <= :max_season" in sql
    assert "ORDER BY g.season, g.kickoff_at, g.game_id" in sql
    assert "game_status =" not in sql and "season_phase IN" not in sql
    assert sql.split(" FROM ")[0] == (
        "SELECT g.game_id, g.season, g.season_phase, g.week, g.kickoff_at, "
        "g.home_team_id, g.away_team_id, g.neutral_site, g.game_status, "
        "r.home_score, r.away_score"
    )
    assert repo.load_replay_inputs(Connection(), [2020]).covered_seasons == (2018, 2019, 2020)


def test_missing_result_visible_and_builder_rejects(game):
    raw = game(home_score=None, away_score=None)
    inputs = repo.load_replay_inputs(Connection([raw]), [2018])
    assert inputs.games == [raw]
    with pytest.raises(ValueError, match="home_score"):
        build_rows(inputs.games, covered_seasons=inputs.covered_seasons, seasons=[2018])


def test_direct_builder_integration_eligibility_and_history(game):
    games = [
        game(),
        game(2, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC)),
        game(3, 1, season_phase="preseason"),
        game(4, 2, game_status="scheduled"),
    ]
    inputs = repo.load_replay_inputs(Connection(reversed(games)), [2019])
    assert len(inputs.games) == 4
    rows = build_rows(inputs.games, covered_seasons=inputs.covered_seasons, seasons=[2019])
    assert len(rows) == 2 and rows[0]["game_id"] == 2
    assert rows[0]["pregame_elo_rating"] == 1507.5
    assert rows[0]["games_prior"] == 1


@pytest.mark.parametrize("seasons", [[], [True], [2018.0], [2018.5], ["2018"], [2017]])
@pytest.mark.parametrize("method", [repo.load_replay_inputs, repo.load_stored])
def test_bad_requests_fail_without_io(seasons, method):
    connection = Connection()
    with pytest.raises(ValueError):
        method(connection, seasons)
    assert connection.calls == []


def test_normalization():
    assert repo.normalize_seasons([2020, np.int64(2018), 2020]) == (2018, 2020)


@pytest.fixture
def rows(game):
    return build_rows(
        [
            game(),
            game(2, season=2019, kickoff_at=datetime(2019, 9, 1, tzinfo=UTC)),
        ],
        covered_seasons=[2018, 2019],
    )


def test_stored_scope_and_order(rows):
    other = dict(rows[0], feature_version="other")
    connection = Connection(stored=[*reversed(rows), other])
    assert repo.load_stored(connection, [2019]) == rows[2:]
    sql = " ".join(str(repo.LOAD_STORED_SQL).split())
    assert "f.feature_version = :version AND f.season IN" in sql
    assert "ORDER BY f.target_kickoff_at, f.game_id, f.is_home DESC" in sql
    assert connection.calls[0][1] == {"version": VERSION, "seasons": (2019,)}


@pytest.mark.parametrize("mutation", ["duplicate", "version", "season", "missing"])
def test_desired_validation_before_writes(rows, mutation):
    desired = deepcopy(rows[:2])
    if mutation == "duplicate":
        desired.append(desired[0])
    elif mutation == "version":
        desired[-1]["feature_version"] = "other"
    elif mutation == "season":
        desired[-1]["season"] = 2020
    else:
        del desired[-1]["source_fingerprint"]
    connection = Connection()
    with pytest.raises((ValueError, KeyError)):
        repo.synchronize(connection, [2018], desired)
    assert connection.calls == []


@pytest.mark.parametrize("batch_size", [0, -1, True, 1.5])
def test_batch_size_rejected(rows, batch_size):
    connection = Connection()
    with pytest.raises(ValueError):
        repo.synchronize(connection, [2018], rows[:2], batch_size=batch_size)
    assert connection.calls == []


def test_insert_noop_update_clocks_and_input_immutability(rows):
    connection = Connection()
    desired = [dict(r, created_at="caller", updated_at="caller") for r in rows]
    saved = deepcopy(desired)
    assert repo.synchronize(connection, [2019, 2018], desired, batch_size=1) == 4
    initial = deepcopy(connection.stored)
    assert repo.synchronize(connection, [2018, 2019], desired) == 0
    assert connection.stored == initial
    changed = deepcopy(desired)
    changed[0]["pregame_elo_rating"] += 1
    assert repo.synchronize(connection, [2018, 2019], changed) == 1
    updated = connection.stored[tuple(changed[0][k] for k in KEY)]
    assert updated["created_at"] == "insert" and updated["updated_at"] == "update"
    assert desired == saved
    for statement, params in connection.calls:
        if statement is repo.UPSERT_SQL:
            assert set(params) == {*FIELDS, "publication_seasons"}
            assert "created_at" not in params and "updated_at" not in params


def test_stale_deletion_scope_and_multiseason(rows):
    other = dict(rows[0], feature_version="other")
    connection = Connection(stored=[*rows, other])
    assert repo.synchronize(connection, [2018], []) == 2
    assert list(connection.stored.values()) == [*rows[2:], other]
    assert repo.synchronize(connection, [2018, 2019], []) == 2
    assert list(connection.stored.values()) == [other]


def test_out_of_scope_existing_key_fails_before_deletion(rows):
    connection = Connection(stored=rows)
    moved = dict(rows[0], season=2019)
    before = deepcopy(connection.stored)
    with pytest.raises(ValueError, match="unrequested"):
        repo.synchronize(connection, [2019], [moved])
    assert connection.stored == before
    assert all(stmt is repo.LOAD_CONFLICTS_SQL for stmt, _ in connection.calls)


def test_sql_semantic_noop_and_scope_guards():
    sql = str(repo.UPSERT_SQL)
    for field in FIELDS:
        if field not in KEY:
            assert f"{field} = EXCLUDED.{field}" in sql
            assert f"team_game_elo_context.{field} IS DISTINCT FROM EXCLUDED.{field}" in sql
    assert "updated_at = CURRENT_TIMESTAMP WHERE" in sql
    assert "created_at" not in sql
    assert "team_game_elo_context.season IN" in sql
    delete = str(repo.DELETE_SQL)
    assert "season IN" in delete and "feature_version = :feature_version" in delete


def test_write_failure_propagates_to_caller_transaction(rows):
    def fail(statement, params):
        if statement is repo.UPSERT_SQL:
            raise RuntimeError("write failed")
        return Result()

    with pytest.raises(RuntimeError, match="write failed"):
        repo.synchronize(SimpleNamespace(execute=fail), [2018], rows[:2])
