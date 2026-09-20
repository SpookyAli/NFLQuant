"""Independent validator, raw corrections, no-op persistence, and season transactions."""

import copy
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from nfl_quant.features.team_game_qb_context import builder, publisher, repository, validation
from nfl_quant.features.team_game_qb_context.sources import prepare_sources


def test_validator_independent_and_coverage(monkeypatch, game_factory, source_factory):
    games = [game_factory(), game_factory(2, week=2), game_factory(3, season=2025)]
    sources = [
        source_factory(),
        source_factory(week=2, player=None),
        source_factory(season=2025, player=11),
        source_factory(season=2025, player=12),
    ]
    rows = builder.build_context_rows(games, sources)
    monkeypatch.setattr(builder, "build_context_rows", lambda *a: pytest.fail("Builder called"))
    report = validation.validate_context(
        games, sources, rows, {11, 12}, [2024, 2025], raw_partition_counts={2024: 2, 2025: 2}
    )
    assert not report["violations"]
    assert report["resolved_count"] == 1
    assert report["missing_count"] == 4
    assert report["ambiguous_count"] == 1
    assert report["resolution_rate"] == 1 / 6
    assert {r["source_era"] for r in report["coverage"]} == {"weekly", "snapshot"}


@pytest.mark.parametrize(
    "field,value",
    [
        ("opponent_team_id", 99),
        ("is_home", False),
        ("qb1_candidate_count", 2),
        ("qb1_player_id", 99),
        ("qb1_resolution_status", "confirmed"),
        ("source_fingerprint", "bad"),
        ("qb1_prior_team_games", 9),
        ("qb1_prior_season_games", 9),
        ("qb1_consecutive_team_games", 9),
        ("team_qb1_changes_season_prior", 9),
        ("qb1_season_share_prior", 0.1),
        ("qb1_changed_from_previous_game", 1),
        ("source_partition_season", 2026),
        ("target_kickoff_at", datetime(2030, 1, 1, tzinfo=UTC)),
        ("source_snapshot_at", datetime(2030, 1, 1, tzinfo=UTC)),
    ],
)
def test_validator_detects_corruption(game_factory, source_factory, field, value):
    games, sources = (
        [game_factory(), game_factory(2, week=2)],
        [source_factory(), source_factory(week=2)],
    )
    rows = builder.build_context_rows(games, sources)
    rows[2][field] = value
    report = validation.validate_context(
        games, sources, rows, {11}, [2024], raw_partition_counts={2024: 2}
    )
    assert any(field in error for error in report["violations"])


def test_validator_duplicates_absence_and_noop(game_factory, source_factory):
    games, sources = [game_factory()], [source_factory()]
    rows = builder.build_context_rows(games, sources)
    report = validation.validate_context(
        games, sources, [rows[0], rows[0]], {11}, [2024], raw_partition_counts={2024: 1}
    )
    assert any("Duplicate" in e for e in report["violations"])
    assert any("Missing" in e for e in report["violations"])
    for row in rows:
        row["updated_at"] = datetime.now(UTC)
    before = validation.no_op_snapshot(rows)
    assert not validation.validate_no_op(before, validation.no_op_snapshot(rows))
    rows[0]["updated_at"] += timedelta(seconds=1)
    assert validation.validate_no_op(before, validation.no_op_snapshot(rows))


def test_version_selection_identity_conflicts_and_unknown_teams():
    now = datetime.now(UTC)
    source = {
        "source_era": "weekly",
        "source_id": 1,
        "club_code": "KC",
        "season": 2024,
        "source_partition_season": 2024,
        "week": 1,
        "game_type": "REG",
        "formation": "Offense",
        "depth_position": "QB",
        "depth_team": "1",
        "gsis_id": "g",
        "espn_id": None,
        "observed_at": now,
        "ingested_at": now,
        "raw_depth_chart_id": 1,
    }
    mapping = [
        {"source_id": 1, "external_id": "KC", "team_id": 1, "valid_from": None, "valid_to": None}
    ]
    external = [{"namespace": "gsis", "external_id": "g", "player_id": 11}]
    corrected = dict(
        source, depth_team="2", raw_depth_chart_id=2, observed_at=now + timedelta(days=1)
    )
    rows = prepare_sources([source, corrected], mapping, external, {11})
    assert len(rows) == 1 and rows[0]["depth_team"] == "2"
    with pytest.raises(ValueError, match="Unmapped"):
        prepare_sources([source], [], external, {11})
    with pytest.raises(ValueError, match="Conflicting"):
        prepare_sources(
            [dict(source, espn_id="e")],
            mapping,
            external + [{"namespace": "espn", "external_id": "e", "player_id": 12}],
            {11, 12},
        )
    anonymous = prepare_sources(
        [dict(source, gsis_id=None, full_name="A Name")], mapping, [], set()
    )
    assert anonymous[0]["player_id"] is None


def test_upsert_noop_guard_duplicate_and_semantic_correction(game_factory, source_factory):
    rows = builder.build_context_rows([game_factory()], [source_factory()])
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0
    assert repository.upsert_rows(connection, rows) == 0
    sql = str(connection.execute.call_args.args[0])
    assert "IS DISTINCT FROM EXCLUDED.source_fingerprint" in sql
    assert "IS DISTINCT FROM EXCLUDED.source_max_observed_at" in sql
    assert "updated_at = CURRENT_TIMESTAMP" in sql and "DELETE" not in sql
    connection.execute.return_value.rowcount = 1
    corrected = copy.deepcopy(rows)
    corrected[0]["qb1_player_id"] = 12
    assert repository.upsert_rows(connection, corrected) == 2
    with pytest.raises(ValueError, match="Duplicate"):
        repository.upsert_rows(connection, [rows[0], rows[0]])


def test_publisher_season_transactions_and_history(monkeypatch, game_factory, source_factory):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execution_options.return_value = connection
    games = [game_factory(1, season=2023), game_factory(2)]
    sources = [source_factory(season=2023), source_factory()]
    monkeypatch.setattr(publisher, "count_raw_partition_rows", lambda c, s: 1)
    monkeypatch.setattr(publisher, "load_inputs", lambda c, s: (games, sources, {11}))
    writes = []

    def write(c, rows):
        writes.extend(rows)
        return len(rows)

    monkeypatch.setattr(publisher, "upsert_rows", write)
    result = publisher.publish_qb_context(engine, [2024])
    assert result.target_games == 1 and result.feature_rows == result.rows_changed == 2
    assert writes[0]["qb1_prior_team_games"] == 1
    connection.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
    connection.begin.assert_called_once()
