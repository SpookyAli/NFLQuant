"""Independent read-only audit of stored integration against published sources."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import isfinite

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import normalize_seasons
from nfl_quant.features.team_game_pregame_context import repository
from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    FIELDS,
    QB_PREDICTORS,
    REST_PREDICTORS,
    TEAM_CONTEXT_PREDICTORS,
    TEAM_TRAVEL_PREDICTORS,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash


def validate_rows(games, qb_rows, availability_rows, rest_rows, travel_rows, venue_rows, stored):
    """Reconstruct expected membership and field copies without builder/publisher calls."""
    violations = []
    expected_keys = set()
    groups = []
    for rows, label in (
        (qb_rows, "qb"),
        (availability_rows, "availability"),
        (rest_rows, "rest"),
        (travel_rows, "travel"),
        (venue_rows, "venue"),
        (stored, "stored"),
    ):
        grouped = defaultdict(list)
        for row in rows:
            grouped[(row.get("game_id"), row.get("team_id") if label != "venue" else None)].append(
                row
            )
        groups.append(grouped)
    targets = [
        g
        for g in games
        if g["game_status"] in ("final", "scheduled")
        and g["kickoff_at"] is not None
        and g["home_team_id"] is not None
        and g["away_team_id"] is not None
        and g["home_team_id"] != g["away_team_id"]
    ]
    if len({g["game_id"] for g in targets}) != len(targets):
        violations.append("Duplicate canonical target")

    def timestamp(value):
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError("Timezone-aware kickoff required")
        return value.astimezone(UTC)

    for game in targets:
        gid = game["game_id"]
        for group in groups[:4]:
            if any(
                k[0] == gid and k[1] not in (game["home_team_id"], game["away_team_id"])
                for k in group
            ):
                violations.append(f"{gid}: wrong upstream team")
        for home in (True, False):
            team = game["home_team_id"] if home else game["away_team_id"]
            opponent = game["away_team_id"] if home else game["home_team_id"]
            key = (gid, team)
            expected_keys.add(key)
            try:
                matches = [
                    group.get(key if i != 4 else (gid, None), []) for i, group in enumerate(groups)
                ]
                for label, rows in zip(
                    ("qb", "availability", "rest", "travel", "venue", "stored"),
                    matches,
                    strict=True,
                ):
                    if len(rows) != 1:
                        raise ValueError(f"{label} cardinality {len(rows)}; expected 1")
                qb, availability, rest, travel, venue, actual = [r[0] for r in matches]
                expected = dict(
                    game_id=gid,
                    team_id=team,
                    opponent_team_id=opponent,
                    is_home=home,
                    season=game["season"],
                    target_kickoff_at=timestamp(game["kickoff_at"]),
                    feature_version=VERSION,
                )
                for source, version, version_field, prefix, predictors in (
                    (
                        qb,
                        "qb_starter_context_v1",
                        "qb_context_feature_version",
                        "qb",
                        QB_PREDICTORS,
                    ),
                    (
                        availability,
                        "team_game_availability_v1",
                        "availability_feature_version",
                        "availability",
                        AVAILABILITY_PREDICTORS,
                    ),
                    (
                        rest,
                        "team_game_rest_context_v1",
                        "rest_context_feature_version",
                        "rest",
                        REST_PREDICTORS,
                    ),
                    (
                        travel,
                        "team_game_travel_context_v1",
                        "travel_context_feature_version",
                        "travel",
                        TEAM_TRAVEL_PREDICTORS,
                    ),
                    (
                        venue,
                        "game_venue_context_v1",
                        "game_venue_feature_version",
                        "game_venue",
                        (),
                    ),
                ):
                    if source["feature_version"] != version:
                        raise ValueError(f"{prefix} version mismatch")
                    identity = (
                        ("game_id",)
                        if source is venue
                        else ("game_id", "team_id", "opponent_team_id", "is_home")
                    )
                    if any(source[f] != expected[f] for f in identity):
                        raise ValueError(f"{prefix} identity mismatch")
                    if timestamp(source["target_kickoff_at"]) != expected["target_kickoff_at"]:
                        raise ValueError(f"{prefix} kickoff mismatch")
                    # Validate target season, not the download partition of QB evidence.
                    if "season" in source and source["season"] != game["season"]:
                        raise ValueError(f"{prefix} season mismatch")
                    expected[version_field] = source["feature_version"]
                    if not source["source_fingerprint"]:
                        raise ValueError(f"{prefix} missing fingerprint")
                    expected[f"{prefix}_source_fingerprint"] = source["source_fingerprint"]
                    expected.update({f: source[f] for f in predictors})
                if (
                    travel["target_venue_id"] != venue["venue_id"]
                    or travel["game_venue_source_fingerprint"] != venue["source_fingerprint"]
                ):
                    raise ValueError("Travel/Game Venue target or lineage mismatch")
                state, count, player = (
                    qb["qb1_resolution_status"],
                    qb["qb1_candidate_count"],
                    qb["qb1_player_id"],
                )
                if not (
                    (state == "resolved" and count == 1 and player is not None)
                    or (state == "missing" and count == 0 and player is None)
                    or (state == "ambiguous" and count > 1 and player is None)
                ):
                    raise ValueError("Invalid QB resolution")
                for field in QB_PREDICTORS:
                    value = qb[field]
                    if value is not None and (not isfinite(value) or value < 0):
                        raise ValueError(f"Invalid QB predictor: {field}")
                if qb["team_qb1_changes_season_prior"] is None:
                    raise ValueError("Missing QB team change count")
                if qb["qb1_changed_from_previous_game"] not in (None, 0, 1):
                    raise ValueError("Invalid QB change flag")
                if qb["qb1_season_share_prior"] is not None and qb["qb1_season_share_prior"] > 1:
                    raise ValueError("Invalid QB share")
                coverage, basis = availability["coverage_status"], availability["source_time_basis"]
                if coverage not in ("present", "missing_source", "no_eligible_pregame_rows"):
                    raise ValueError("Invalid Availability coverage")
                if basis not in (
                    "source_modified",
                    "observed_at",
                    "week_aligned_backfill",
                    "missing_source",
                ):
                    raise ValueError("Invalid Availability time basis")
                if (basis == "missing_source") != (coverage == "missing_source"):
                    raise ValueError("Availability coverage/time basis mismatch")
                if any(
                    (availability[f] is None) != (coverage != "present")
                    for f in AVAILABILITY_PREDICTORS
                ):
                    raise ValueError("Availability NULL semantics")
                if any(
                    availability[f] is not None
                    and (not isinstance(availability[f], int) or availability[f] < 0)
                    for f in AVAILABILITY_PREDICTORS
                ):
                    raise ValueError("Invalid Availability counts")
                hours = rest["rest_hours_since_previous_kickoff"]
                if hours is not None and (not isfinite(hours) or hours <= 0):
                    raise ValueError("Invalid Rest hours")
                for field in ("short_rest_flag", "extended_rest_flag"):
                    if rest[field] is not None and not isinstance(rest[field], bool):
                        raise ValueError("Invalid Rest flag")
                for field in ("games_in_prior_14_days", "games_in_prior_21_days"):
                    if not isinstance(rest[field], int) or rest[field] < 0:
                        raise ValueError("Invalid Rest count")
                if travel["anchor_venue_id"] is None or travel["target_venue_id"] is None:
                    raise ValueError("Missing Travel venue")
                distance, signed, absolute = (travel[f] for f in TEAM_TRAVEL_PREDICTORS)
                if (
                    any(v is None or not isfinite(v) for v in (distance, signed, absolute))
                    or distance < 0
                    or absolute != abs(signed)
                ):
                    raise ValueError("Invalid Travel predictors")
                expected.update(
                    qb1_player_id=player,
                    qb1_resolution_status=state,
                    qb1_candidate_count=count,
                    availability_coverage_status=coverage,
                    availability_source_time_basis=basis,
                    anchor_venue_id=travel["anchor_venue_id"],
                    target_venue_id=travel["target_venue_id"],
                )
                expected["source_fingerprint"] = build_source_record_hash(
                    {f: expected[f] for f in FIELDS if f != "source_fingerprint"}
                )
                for field in FIELDS:
                    value = actual[field]
                    if field == "target_kickoff_at":
                        value = timestamp(value)
                    if value != expected[field]:
                        violations.append(f"{key}: {field} mismatch")
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                violations.append(f"{key}: {exc}")
    for key in groups[-1].keys() - expected_keys:
        violations.append(f"Extra stored row: {key}")
    clocks = [r["updated_at"] for r in stored if r.get("updated_at") is not None]
    return {
        "target_games": len(targets),
        "expected_team_rows": 2 * len(targets),
        "stored_team_rows": len(stored),
        "rows_by_season": dict(Counter(r["season"] for r in stored)),
        "qb_resolution_distribution": dict(Counter(r.get("qb1_resolution_status") for r in stored)),
        "availability_coverage_distribution": dict(
            Counter(r.get("availability_coverage_status") for r in stored)
        ),
        "availability_source_time_basis_distribution": dict(
            Counter(r.get("availability_source_time_basis") for r in stored)
        ),
        "predictor_null_counts": {
            f: sum(r.get(f) is None for r in stored) for f in TEAM_CONTEXT_PREDICTORS
        },
        "violation_count": len(violations),
        "violations": violations,
        "max_updated_at": max(clocks) if clocks else None,
    }


def validate_pregame_context(engine, seasons):
    seasons = tuple(normalize_seasons(seasons))
    inputs = [[] for _ in range(7)]
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            for season in seasons:
                for dest, loader in zip(
                    inputs,
                    (
                        repository.load_games,
                        repository.load_qb,
                        repository.load_availability,
                        repository.load_rest,
                        repository.load_travel,
                        repository.load_venue,
                        repository.load_stored,
                    ),
                    strict=True,
                ):
                    dest.extend(loader(connection, season))
    report = validate_rows(*inputs)
    report["requested_seasons"] = list(seasons)
    return report
