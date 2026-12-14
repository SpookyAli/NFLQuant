"""Shares over asserted complete totals, never inferred from partial player populations."""

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from nfl_quant.features.player_game_usage.calculator import calculate_player_game_usage
from nfl_quant.features.player_game_usage.definitions import (
    IDENTITY_FIELDS,
    PLAYER_GAME_USAGE_VERSION,
    STAT_FIELDS,
)
from nfl_quant.features.player_pregame_rolling import selection
from nfl_quant.features.player_usage_share.definitions import (
    PLAYER_GAME_USAGE_SHARE_VERSION,
    PLAYER_PREGAME_USAGE_SHARE_VERSION,
    SHARE_STATISTICS,
    TEAM_INTEGER_MAX,
    TEAM_TOTAL_FIELDS,
    TEAM_YARDAGE_MIN,
)
from nfl_quant.ingestion.nflverse.player_stats_contract import integer


def _availability(value):
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        return value.astimezone(UTC)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "available_at must be a timezone-aware datetime representable in UTC"
        ) from exc


def _team_index(team_totals):
    if isinstance(team_totals, (str, bytes, Mapping)) or not isinstance(team_totals, Iterable):
        raise ValueError("team_totals must be an iterable of mappings")
    index = {}
    for row in team_totals:
        if not isinstance(row, Mapping):
            raise ValueError("Each team total must be a mapping")
        missing = set(TEAM_TOTAL_FIELDS) - row.keys()
        if missing:
            raise ValueError(f"Missing required team total fields: {sorted(missing)}")
        values = {
            name: integer(row[name], name, 1, TEAM_INTEGER_MAX) for name in ("game_id", "team_id")
        }
        values.update(
            {
                name: integer(
                    row[name],
                    name,
                    TEAM_YARDAGE_MIN if name.endswith("yards") else 0,
                    TEAM_INTEGER_MAX,
                )
                for name in STAT_FIELDS
            }
        )
        source = row["denominator_source"]
        if not isinstance(source, str) or not source.strip():
            raise ValueError("denominator_source must be nonempty source text")
        if type(row["coverage_complete"]) is not bool or not row["coverage_complete"]:
            raise ValueError(
                "coverage_complete must be explicitly True; incomplete totals rejected"
            )
        values.update(
            available_at=_availability(row["available_at"]),
            denominator_source=source.strip(),
            coverage_complete=True,
            # Same additive formulas as PA-01, with wider team input bounds.
            opportunities=values["targets"] + values["carries"],
            touches=values["receptions"] + values["carries"],
            scrimmage_yards=values["receiving_yards"] + values["rushing_yards"],
            scrimmage_touchdowns=values["receiving_tds"] + values["rushing_tds"],
        )
        identity = (values["game_id"], values["team_id"])
        if identity in index:
            raise ValueError(f"Duplicate team-game denominator identity: {identity}")
        index[identity] = values
    return index


def _count_compatibility(player, team):
    for statistic in SHARE_STATISTICS.values():
        if not statistic.endswith("yards") and player[statistic] > team[statistic]:
            raise ValueError(f"Player {statistic} exceeds complete team total")


def _shares(pairs):
    shares = {}
    for metric, statistic in SHARE_STATISTICS.items():
        numerator = sum(player[statistic] for player, _ in pairs)
        denominator = sum(team[statistic] for _, team in pairs)
        shares[metric] = numerator / denominator if denominator else None
    return shares


def calculate_player_game_usage_share(
    player_rows: Iterable[Mapping[str, Any]], team_totals: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Return descriptive 20-field rows, sorted at PA-01's player-game grain.

    No game-level information cutoff is inferred. Missing exact denominators are
    explicit; presence and coverage are caller assertions, not certification.
    """
    players = calculate_player_game_usage(player_rows)
    teams = _team_index(team_totals)
    output = []
    for player in players:
        team = teams.get((player["game_id"], player["team_id"]))
        if team is not None:
            _count_compatibility(player, team)
        output.append(
            {
                **{name: player[name] for name in IDENTITY_FIELDS},
                "feature_version": PLAYER_GAME_USAGE_SHARE_VERSION,
                "source_feature_version": PLAYER_GAME_USAGE_VERSION,
                "denominator_present": team is not None,
                "denominator_available_at": team["available_at"] if team is not None else None,
                "denominator_source": team["denominator_source"] if team is not None else None,
                "denominator_coverage_complete": True if team is not None else None,
                **_shares([(player, team)] if team is not None else []),
            }
        )
    return output


def _paired(selected, teams, cutoff):
    pairs = []
    for player in selected:
        team = teams.get((player["game_id"], player["team_id"]))
        if team is None:
            continue
        if team["available_at"] < player["completed_at"]:
            raise ValueError("Team available_at must not precede historical completed_at")
        _count_compatibility(player, team)
        if team["available_at"] < cutoff:
            pairs.append((player, team))
    return pairs


def calculate_player_pregame_usage_share(
    history: Iterable[Mapping[str, Any]],
    contexts: Iterable[Mapping[str, Any]],
    team_totals: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return 48-field rows at the shared player-game/information-cutoff grain.

    Select player windows first. Missing/late denominators reduce paired coverage
    only; windows are never extended. Aggregate paired numerators/denominators.
    """
    selections = selection.select_player_pregame_windows(history, contexts)
    teams = _team_index(team_totals)
    output = []
    for target, windows in selections:
        result = {
            **target,
            "feature_version": PLAYER_PREGAME_USAGE_SHARE_VERSION,
            "source_feature_version": PLAYER_GAME_USAGE_VERSION,
        }
        for window, selected in windows.items():
            pairs = _paired(selected, teams, target["information_cutoff_at"])
            result[f"{window}_games"] = len(selected)
            result[f"{window}_paired_games"] = len(pairs)
            result.update({f"{window}_{name}": value for name, value in _shares(pairs).items()})
        output.append(result)
    return output
