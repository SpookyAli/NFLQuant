"""Source-modification-time filtering over retained source records."""

from collections import defaultdict

from nfl_quant.features.player_game_availability.contract import VERSION as PLAYER_VERSION
from nfl_quant.features.player_game_availability.contract import (
    canonical_fields,
    player_row,
    status,
)
from nfl_quant.features.team_game_availability.definitions import PREDICTORS, VERSION, check_options
from nfl_quant.ingestion.hashing import build_source_record_hash
from nfl_quant.ingestion.nflverse.injury_contract import aware, schema_era, validate_record


def identities(external, players):
    result = {}
    for r in external:
        if r["namespace"] != "gsis":
            continue
        key = r["external_id"]
        if key in result or r["player_id"] not in players:
            raise ValueError("Conflicting GSIS mapping or missing canonical player")
        result[key] = r["player_id"]
    return result


def source_slice(game, team, raw, mappings):
    day = aware(game["kickoff_at"]).date()
    kind = "REG" if game["season_phase"] == "regular" else game["round_code"]
    result = []
    for row in raw:
        if (row["season"], row["week"], row["game_type"]) != (game["season"], game["week"], kind):
            continue
        matches = {
            m["team_id"]
            for m in mappings
            if m["source_id"] == row["source_id"]
            and m["external_id"] == row["team"]
            and (m["valid_from"] is None or m["valid_from"] <= day)
            and (m["valid_to"] is None or m["valid_to"] >= day)
        }
        if len(matches) != 1:
            raise ValueError(f"Unresolved injury team mapping: {row['team']}")
        if team in matches:
            result.append(row)
    return result


def select_sources(rows, season, kickoff, policy):
    groups = defaultdict(list)
    for row in rows:
        groups[row["gsis_id"]].append(row)
    basis = (
        "source_modified"
        if season <= 2024
        else ("week_aligned_backfill" if policy == "week-aligned" else "observed_at")
    )
    selected = []
    for versions in groups.values():
        if basis == "week_aligned_backfill":
            eligible = versions
        else:
            clock = "date_modified" if basis == "source_modified" else "first_observed_at"
            eligible = [r for r in versions if r[clock] is not None and r[clock] < kickoff]
            if eligible:
                latest = max(r[clock] for r in eligible)
                eligible = [r for r in eligible if r[clock] == latest]
            elif basis == "observed_at":
                raise ValueError(
                    "Modern source has no pre-kickoff observation; explicit backfill "
                    "policy is required"
                )
        unique = {r["source_record_hash"]: r for r in eligible}
        if len(unique) > 1:
            raise ValueError("Conflicting latest injury revisions; selection is unresolved")
        selected.extend(unique.values())
    return selected, basis


def team_fingerprint(row, sources, selected):
    return build_source_record_hash(
        {
            "team": canonical_fields(row),
            "raw": sorted(
                (r["source_record_hash"], aware(r["first_observed_at"]).isoformat())
                for r in sources
            ),
            "players": sorted(r["source_fingerprint"] for r in selected),
        }
    )


def build_rows(games, raw, mappings, external, players, *, policy="reject"):
    check_options(1, policy)
    ids = identities(external, players)
    for r in raw:
        validate_record(r)
        status(r["report_status"])
        status(r["practice_status"], practice=True)
        if r["gsis_id"] not in ids:
            raise ValueError("Unmapped GSIS ID; run injury ingestion first")
    player_rows, team_rows = [], []
    for game in games:
        for home in (True, False):
            team, opponent = (game["home_team_id"], game["away_team_id"])
            if not home:
                team, opponent = opponent, team
            base = dict(
                game_id=game["game_id"],
                team_id=team,
                opponent_team_id=opponent,
                is_home=home,
                target_kickoff_at=game["kickoff_at"],
            )
            sources = source_slice(game, team, raw, mappings)
            chosen, basis = select_sources(sources, game["season"], game["kickoff_at"], policy)
            selected = [player_row(base, r, ids[r["gsis_id"]], basis) for r in chosen]
            if len({r["player_id"] for r in selected}) != len(selected):
                raise ValueError("Multiple GSIS IDs resolve to one player in the source slice")
            coverage = (
                "present"
                if selected
                else ("no_eligible_pregame_rows" if sources else "missing_source")
            )
            if not sources:
                basis = "missing_source"
            clock = (
                "source_modified_at"
                if basis == "source_modified"
                else ("source_first_observed_at" if basis == "observed_at" else None)
            )
            row = dict(
                base,
                feature_version=VERSION,
                coverage_status=coverage,
                source_time_basis=basis,
                source_rows=len(sources),
                selected_player_rows=len(selected),
                source_feature_version=PLAYER_VERSION,
                source_schema_era=schema_era(game["season"]),
                source_max_time=max((r[clock] for r in selected), default=None) if clock else None,
            )
            row.update(dict.fromkeys(PREDICTORS, None))
            row.update(report_note_count=0, practice_note_count=0)
            if selected:
                row.update(
                    listed_player_count=len(selected),
                    report_status_known_count=sum(r["report_status"] is not None for r in selected),
                    practice_status_known_count=sum(
                        r["practice_status"] is not None for r in selected
                    ),
                )
                for field, value in (
                    ("report_out", "out"),
                    ("report_doubtful", "doubtful"),
                    ("report_questionable", "questionable"),
                    ("practice_dnp", "did_not_participate"),
                    ("practice_limited", "limited"),
                    ("practice_full", "full"),
                    ("report_note", "note"),
                    ("practice_note", "note"),
                ):
                    category = "report_status" if field.startswith("report") else "practice_status"
                    row[field + "_count"] = sum(r[category] == value for r in selected)
            row["source_fingerprint"] = team_fingerprint(row, sources, selected)
            player_rows.extend(selected)
            team_rows.append(row)
    return player_rows, team_rows
