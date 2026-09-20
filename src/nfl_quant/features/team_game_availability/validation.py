"""Read-only independent source selection and arithmetic checks, not builder replay."""

from collections import Counter, defaultdict

from sqlalchemy import text

from nfl_quant.features.player_game_availability.contract import (
    STATE_FIELDS,
    canonical_fields,
    clean,
    fingerprint,
    status,
)
from nfl_quant.features.player_game_availability.contract import VERSION as PLAYER_VERSION
from nfl_quant.features.team_game_availability.definitions import (
    KEY,
    PLAYER_KEY,
    PREDICTORS,
    VERSION,
)
from nfl_quant.features.team_game_availability.repository import load_inputs, load_stored
from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.injury_contract import aware, schema_era, validate_record


def snapshot(players, teams, raw):
    """Portable evidence for comparing no-op reruns without validator writes."""
    result = {}
    for label, rows, key in (("player", players, PLAYER_KEY), ("team", teams, KEY)):
        for row in rows:
            name = label + ":" + ":".join(str(row[k]) for k in key)
            result[name] = {
                "semantic_hash": build_source_record_hash(
                    {**canonical_fields(row), "source_fingerprint": row["source_fingerprint"]}
                ),
                "created_at": str(row.get("created_at")),
                "updated_at": str(row.get("updated_at")),
            }
    for row in raw:
        result["raw:" + row["source_record_hash"]] = {
            "first_observed_at": str(row["first_observed_at"])
        }
    return result


def validate_rows(
    games,
    raw,
    mappings,
    external,
    identities,
    player_rows,
    team_rows,
    *,
    policy="reject",
    baseline=None,
):
    violations = []

    def check(ok, message):
        if not ok:
            violations.append(message)

    check(policy in {"reject", "week-aligned"}, "Unknown backfill policy")
    ids = defaultdict(set)
    for row in external:
        if row["namespace"] == "gsis":
            ids[row["external_id"]].add(row["player_id"])
    valid_ids = {k: next(iter(v)) for k, v in ids.items() if len(v) == 1 and v <= identities}
    check(len(valid_ids) == len(ids), "Conflicting or absent canonical GSIS mappings")
    invalid_status = False
    for row in raw:
        check(row["gsis_id"] in valid_ids, "Unmapped injury GSIS ID")
        try:
            validate_record(row)
            status(row["report_status"])
            status(row["practice_status"], practice=True)
        except ValueError as exc:
            violations.append(str(exc))
            invalid_status = True
    check(
        len({tuple(r[k] for k in PLAYER_KEY) for r in player_rows}) == len(player_rows),
        "Duplicate player keys",
    )
    check(
        len({tuple(r[k] for k in KEY) for r in team_rows}) == len(team_rows), "Duplicate team keys"
    )
    expected_slices = {
        (g["game_id"], t) for g in games for t in (g["home_team_id"], g["away_team_id"])
    }
    check(
        {(r["game_id"], r["team_id"]) for r in team_rows} == expected_slices,
        "Target team-game population mismatch",
    )
    check(
        all((r["game_id"], r["team_id"]) in expected_slices for r in player_rows),
        "Player row outside target population",
    )
    for game in games:
        kickoff = aware(game["kickoff_at"])
        kind = "REG" if game["season_phase"] == "regular" else game["round_code"]
        for home, team, opponent in (
            (True, game["home_team_id"], game["away_team_id"]),
            (False, game["away_team_id"], game["home_team_id"]),
        ):
            label = f"{game['game_id']}/{team}"
            sources = []
            for row in raw:
                if (row["season"], row["week"], row["game_type"]) != (
                    game["season"],
                    game["week"],
                    kind,
                ):
                    continue
                candidates = {
                    m["team_id"]
                    for m in mappings
                    if (m["source_id"], m["external_id"]) == (row["source_id"], row["team"])
                    and (m["valid_from"] is None or m["valid_from"] <= kickoff.date())
                    and (m["valid_to"] is None or m["valid_to"] >= kickoff.date())
                }
                check(len(candidates) == 1, f"{label}: ambiguous/missing team mapping")
                if candidates == {team}:
                    sources.append(row)
            by_player = defaultdict(list)
            for row in sources:
                by_player[row["gsis_id"]].append(row)
            basis = (
                "source_modified"
                if game["season"] <= 2024
                else ("week_aligned_backfill" if policy == "week-aligned" else "observed_at")
            )
            expected = {}
            for gsis, versions in by_player.items():
                if basis == "week_aligned_backfill":
                    choices = {r["source_record_hash"]: r for r in versions}
                else:
                    field = "date_modified" if basis == "source_modified" else "first_observed_at"
                    eligible = sorted(
                        (r for r in versions if r[field] is not None and r[field] < kickoff),
                        key=lambda r: r[field],
                        reverse=True,
                    )
                    choices = (
                        {
                            r["source_record_hash"]: r
                            for r in eligible
                            if r[field] == eligible[0][field]
                        }
                        if eligible
                        else {}
                    )
                    if basis == "observed_at":
                        check(bool(choices), f"{label}: modern observation not pre-kickoff")
                check(len(choices) <= 1, f"{label}: conflicting source versions")
                if len(choices) == 1:
                    expected[gsis] = next(iter(choices.values()))
            selected = [
                r for r in player_rows if (r["game_id"], r["team_id"]) == (game["game_id"], team)
            ]
            check(
                {r["gsis_id"] for r in selected} == set(expected),
                f"{label}: selected player population mismatch",
            )
            for p in selected:
                check(p["feature_version"] == PLAYER_VERSION, f"{label}: player version")
                check(
                    p["opponent_team_id"] == opponent
                    and p["is_home"] == home
                    and p["target_kickoff_at"] == kickoff,
                    f"{label}: player orientation/kickoff",
                )
                check(p["player_id"] == valid_ids.get(p["gsis_id"]), f"{label}: GSIS integrity")
                check(p["source_fingerprint"] == fingerprint(p), f"{label}: player fingerprint")
                source = expected.get(p["gsis_id"])
                if source is None:
                    continue
                for target, field in (
                    ("source_record_hash", "source_record_hash"),
                    ("source_partition_season", "source_partition_season"),
                    ("source_modified_at", "date_modified"),
                    ("source_first_observed_at", "first_observed_at"),
                ):
                    check(p[target] == source[field], f"{label}: player provenance {target}")
                check(p["source_time_basis"] == basis, f"{label}: player time basis")
                check(
                    p["canonical_position"] == clean(source["position"]),
                    f"{label}: canonical position",
                )
                if not invalid_status:
                    for field in STATE_FIELDS:
                        value = (
                            status(source[field], practice=field == "practice_status")
                            if field.endswith("status")
                            else clean(source[field])
                        )
                        check(p[field] == value, f"{label}: canonical {field}")
            stored = [
                r for r in team_rows if (r["game_id"], r["team_id"]) == (game["game_id"], team)
            ]
            if len(stored) != 1:
                continue
            row = stored[0]
            coverage = (
                "present"
                if expected
                else ("no_eligible_pregame_rows" if sources else "missing_source")
            )
            if not sources:
                basis = "missing_source"
            check(row["feature_version"] == VERSION, f"{label}: team version")
            check(
                row["opponent_team_id"] == opponent
                and row["is_home"] == home
                and row["target_kickoff_at"] == kickoff,
                f"{label}: team orientation/kickoff",
            )
            check(row["source_time_basis"] == basis, f"{label}: team time basis")
            check(row["coverage_status"] == coverage, f"{label}: coverage")
            check(row["source_rows"] == len(sources), f"{label}: source row count")
            check(row["selected_player_rows"] == len(expected), f"{label}: selected row count")
            check(row["source_feature_version"] == PLAYER_VERSION, f"{label}: source version")
            check(row["source_schema_era"] == schema_era(game["season"]), f"{label}: schema era")
            times = (
                [
                    r["date_modified"] if basis == "source_modified" else r["first_observed_at"]
                    for r in expected.values()
                ]
                if basis in {"source_modified", "observed_at"}
                else []
            )
            check(row["source_max_time"] == max(times, default=None), f"{label}: maximum time")
            reports = Counter(p["report_status"] for p in selected)
            practices = Counter(p["practice_status"] for p in selected)
            values = dict(
                zip(
                    PREDICTORS,
                    (
                        len(selected),
                        len(selected) - reports[None],
                        reports["out"],
                        reports["doubtful"],
                        reports["questionable"],
                        len(selected) - practices[None],
                        practices["did_not_participate"],
                        practices["limited"],
                        practices["full"],
                    ),
                    strict=True,
                )
            )
            for field, count in values.items():
                check(
                    row[field] == (count if coverage == "present" else None),
                    f"{label}: count/null arithmetic {field}",
                )
                check(row[field] is None or row[field] >= 0, f"{label}: negative {field}")
            check(row["report_note_count"] == reports["note"], f"{label}: report notes")
            check(row["practice_note_count"] == practices["note"], f"{label}: practice notes")
            computed = build_source_record_hash(
                {
                    "team": canonical_fields(row),
                    "raw": sorted(
                        (r["source_record_hash"], aware(r["first_observed_at"]).isoformat())
                        for r in sources
                    ),
                    "players": sorted(p["source_fingerprint"] for p in selected),
                }
            )
            check(row["source_fingerprint"] == computed, f"{label}: team fingerprint")
    current = snapshot(player_rows, team_rows, raw)
    if baseline is not None:
        for key, prior in baseline.items():
            if key.startswith("raw:"):
                check(current.get(key) == prior, f"{key}: first observation changed/disappeared")
            elif key in current and prior["semantic_hash"] == current[key]["semantic_hash"]:
                check(prior == current[key], f"{key}: unchanged row clocks changed")
    source_ids = {r["gsis_id"] for r in raw}
    return {
        "target_games": len(games),
        "expected_team_game_rows": len(games) * 2,
        "stored_rows": len(team_rows),
        "stored_player_rows": len(player_rows),
        "coverage_status": dict(Counter(r["coverage_status"] for r in team_rows)),
        "source_time_basis": dict(Counter(r["source_time_basis"] for r in team_rows)),
        "listed_players": sum(r["listed_player_count"] or 0 for r in team_rows),
        "report_status_known": sum(r["report_status_known_count"] or 0 for r in team_rows),
        "practice_status_known": sum(r["practice_status_known_count"] or 0 for r in team_rows),
        "null_counts": {k: sum(r[k] is None for r in team_rows) for k in PREDICTORS},
        "source_missing_slices": sum(r["coverage_status"] == "missing_source" for r in team_rows),
        "player_identity_resolution": {
            "source_players": len(source_ids),
            "mapped": len(source_ids & valid_ids.keys()),
            "unmapped": len(source_ids - valid_ids.keys()),
        },
        "idempotence_baseline_checked": baseline is not None,
        "violations": violations,
        "snapshot": current,
    }


def validate_availability(engine, seasons, *, modern_backfill_policy="reject", baseline=None):
    reports = {}
    for season in normalize_seasons(seasons):
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                reports[str(season)] = validate_rows(
                    *load_inputs(connection, season),
                    *load_stored(connection, season),
                    policy=modern_backfill_policy,
                    baseline=baseline[str(season)]["snapshot"] if baseline is not None else None,
                )
    return reports
