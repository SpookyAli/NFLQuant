"""Strict integration of published context; no predictive transformations."""

from datetime import UTC, datetime
from math import isfinite

from nfl_quant.features.team_game_pregame_context.definitions import (
    AVAILABILITY_PREDICTORS,
    FIELDS,
    QB_PREDICTORS,
    REST_PREDICTORS,
    TEAM_TRAVEL_PREDICTORS,
    VERSION,
)
from nfl_quant.ingestion.hashing import build_source_record_hash


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Context kickoff must be timezone-aware")
    return value.astimezone(UTC)


def index_rows(rows, keys, label):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise ValueError(f"Duplicate {label}: {key}")
        result[key] = row
    return result


def check_semantics(qb, availability, rest, travel):
    status, count, player = (
        qb["qb1_resolution_status"],
        qb["qb1_candidate_count"],
        qb["qb1_player_id"],
    )
    if not isinstance(count, int) or not (
        (status == "resolved" and count == 1 and player is not None)
        or (status == "missing" and count == 0 and player is None)
        or (status == "ambiguous" and count > 1 and player is None)
    ):
        raise ValueError("Invalid QB resolution semantics")
    for field in QB_PREDICTORS:
        value = qb[field]
        if value is not None and (not isfinite(value) or value < 0):
            raise ValueError(f"Invalid QB predictor: {field}")
    if qb["team_qb1_changes_season_prior"] is None:
        raise ValueError("QB team change count is required")
    if qb["qb1_changed_from_previous_game"] not in (None, 0, 1):
        raise ValueError("Invalid QB changed flag")
    if qb["qb1_season_share_prior"] is not None and qb["qb1_season_share_prior"] > 1:
        raise ValueError("Invalid QB share")
    coverage, basis = availability["coverage_status"], availability["source_time_basis"]
    if coverage not in {"present", "missing_source", "no_eligible_pregame_rows"}:
        raise ValueError("Invalid Availability coverage")
    if basis not in {"source_modified", "observed_at", "week_aligned_backfill", "missing_source"}:
        raise ValueError("Invalid Availability time basis")
    if (coverage == "missing_source") != (basis == "missing_source"):
        raise ValueError("Availability coverage/time basis mismatch")
    for field in AVAILABILITY_PREDICTORS:
        value = availability[field]
        if (value is None) != (coverage != "present"):
            raise ValueError(f"Availability NULL semantics: {field}")
        if value is not None and (not isinstance(value, int) or value < 0):
            raise ValueError(f"Invalid Availability count: {field}")
    hours = rest["rest_hours_since_previous_kickoff"]
    if hours is not None and (not isfinite(hours) or hours <= 0):
        raise ValueError("Invalid Rest hours")
    for field in ("short_rest_flag", "extended_rest_flag"):
        if rest[field] is not None and not isinstance(rest[field], bool):
            raise ValueError(f"Invalid Rest flag: {field}")
    for field in ("games_in_prior_14_days", "games_in_prior_21_days"):
        if not isinstance(rest[field], int) or rest[field] < 0:
            raise ValueError(f"Invalid Rest count: {field}")
    for field in TEAM_TRAVEL_PREDICTORS:
        if travel[field] is None or not isfinite(travel[field]):
            raise ValueError(f"Travel requires finite values: {field}")
    distance, signed, absolute = (travel[f] for f in TEAM_TRAVEL_PREDICTORS)
    if distance < 0 or absolute != abs(signed):
        raise ValueError("Invalid Travel distance/timezone shift")
    if travel["anchor_venue_id"] is None or travel["target_venue_id"] is None:
        raise ValueError("Travel requires anchor and target venue")


def build_rows(games, qb_rows, availability_rows, rest_rows, travel_rows, venue_rows):
    """Integrate valid canonical targets in kickoff/game/home-before-away order."""
    targets = [
        g
        for g in games
        if g["game_status"] in {"final", "scheduled"}
        and g["kickoff_at"] is not None
        and g["home_team_id"] is not None
        and g["away_team_id"] is not None
        and g["home_team_id"] != g["away_team_id"]
    ]
    target_index = index_rows(targets, ("game_id",), "target")
    sources = (
        ("qb", "qb_starter_context_v1", qb_rows, QB_PREDICTORS, "qb_context_feature_version"),
        (
            "availability",
            "team_game_availability_v1",
            availability_rows,
            AVAILABILITY_PREDICTORS,
            "availability_feature_version",
        ),
        (
            "rest",
            "team_game_rest_context_v1",
            rest_rows,
            REST_PREDICTORS,
            "rest_context_feature_version",
        ),
        (
            "travel",
            "team_game_travel_context_v1",
            travel_rows,
            TEAM_TRAVEL_PREDICTORS,
            "travel_context_feature_version",
        ),
    )
    indexes = [index_rows(rows, ("game_id", "team_id"), label) for label, _, rows, _, _ in sources]
    venues = index_rows(venue_rows, ("game_id",), "Game Venue")
    # Rows for non-target games can legitimately remain in upstream season partitions.
    for source in indexes:
        for game_id, team_id in source:
            if (game_id,) in target_index:
                game = target_index[(game_id,)]
                if team_id not in (game["home_team_id"], game["away_team_id"]):
                    raise ValueError("Wrong upstream team")
    output = []
    for game in sorted(targets, key=lambda g: (utc(g["kickoff_at"]), g["game_id"])):
        if game["season"] < 2018:
            raise ValueError("Invalid target season")
        venue = venues.get((game["game_id"],))
        if venue is None:
            raise ValueError("Missing Game Venue")
        if (
            venue["feature_version"] != "game_venue_context_v1"
            or venue["season"] != game["season"]
            or utc(venue["target_kickoff_at"]) != utc(game["kickoff_at"])
        ):
            raise ValueError("Game Venue identity/version mismatch")
        for home in (True, False):
            team, opponent = (game["home_team_id"], game["away_team_id"])
            if not home:
                team, opponent = opponent, team
            row = dict(
                game_id=game["game_id"],
                team_id=team,
                opponent_team_id=opponent,
                is_home=home,
                season=game["season"],
                target_kickoff_at=utc(game["kickoff_at"]),
                feature_version=VERSION,
                game_venue_feature_version=venue["feature_version"],
                game_venue_source_fingerprint=venue["source_fingerprint"],
            )
            selected = []
            for (label, version, _, predictors, version_field), index in zip(
                sources, indexes, strict=True
            ):
                upstream = index.get((game["game_id"], team))
                if upstream is None:
                    raise ValueError(f"Missing {label} for game/team {(game['game_id'], team)}")
                for field in ("game_id", "team_id", "opponent_team_id", "is_home"):
                    if upstream[field] != row[field]:
                        raise ValueError(f"{label} {field} mismatch")
                if upstream["feature_version"] != version:
                    raise ValueError(f"{label} version mismatch")
                if utc(upstream["target_kickoff_at"]) != row["target_kickoff_at"]:
                    raise ValueError(f"{label} kickoff mismatch")
                # QB source_partition_season is provenance, not the target season.
                # Modern QB snapshots may originate in an earlier retained partition.
                if "season" in upstream and upstream["season"] != game["season"]:
                    raise ValueError(f"{label} season mismatch")
                row[version_field] = upstream["feature_version"]
                row[f"{label}_source_fingerprint"] = upstream["source_fingerprint"]
                row.update({f: upstream[f] for f in predictors})
                selected.append(upstream)
            qb, availability, rest, travel = selected
            check_semantics(qb, availability, rest, travel)
            if (
                travel["target_venue_id"] != venue["venue_id"]
                or travel["game_venue_source_fingerprint"] != venue["source_fingerprint"]
            ):
                raise ValueError("Travel/Game Venue target or lineage mismatch")
            row.update(
                {
                    f: qb[f]
                    for f in ("qb1_player_id", "qb1_resolution_status", "qb1_candidate_count")
                }
            )
            row.update(
                availability_coverage_status=availability["coverage_status"],
                availability_source_time_basis=availability["source_time_basis"],
                anchor_venue_id=travel["anchor_venue_id"],
                target_venue_id=travel["target_venue_id"],
            )
            if any(
                not row[f]
                for f in FIELDS
                if f.endswith("source_fingerprint") and f != "source_fingerprint"
            ):
                raise ValueError("Missing upstream fingerprint")
            row["source_fingerprint"] = build_source_record_hash(
                {f: row[f] for f in FIELDS if f != "source_fingerprint"}
            )
            output.append({f: row[f] for f in FIELDS})
    return output
