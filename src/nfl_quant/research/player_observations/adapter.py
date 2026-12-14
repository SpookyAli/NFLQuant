"""Pure pinned-input research projection; no IO, identity creation or publication."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime

from nfl_quant.core.players.synchronization.source import verify_player_stats_raw
from nfl_quant.features.player_pregame_rolling.definitions import SEASON_PHASES
from nfl_quant.ingestion.hashing import build_source_record_hash, canonical_json
from nfl_quant.ingestion.nflverse.player_stats_contract import integer
from nfl_quant.research.player_observations.definitions import (
    ACCEPTED_FIELDS,
    EVALUATION_CLASS,
    EXCLUDED_FIELDS,
    EXCLUSION_REASONS,
    GAME_FIELDS,
    HASH_VALIDATION_MODES,
    MAPPING_FIELDS,
    MEMBERSHIP_FIELDS,
    PROVENANCE_FIELDS,
    RAW_FIELDS,
    SNAPSHOT_FIELDS,
    SOURCE_PHASES,
    STAT_FIELDS,
    VERSION,
)


def _required(value, fields):
    if not isinstance(value, Mapping):
        raise ValueError("Each supplied record must be a mapping")
    missing = set(fields) - value.keys()
    if missing:
        raise ValueError(f"Missing required fields: {sorted(missing)}")


def _rows(values, fields):
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise ValueError("Inputs must be iterables of mappings")
    rows = list(values)
    for row in rows:
        _required(row, fields)
    return rows


def _id(value, name):
    return integer(value, name, 1, 2**63 - 1)


def _season(value):
    return integer(value, "season", 1920, 32767)


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")
    return value


def _hash(value, name):
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{name} must be a lowercase SHA-256 reference")
    return value


def _boolean(value, name):
    if type(value) is not bool:
        raise ValueError(f"{name} must be a genuine boolean")
    return value


def _utc(value, name):
    try:
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError
        return value.astimezone(UTC)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{name} must be a timezone-aware datetime representable in UTC") from exc


def _date(value, name):
    if value is not None and type(value) is not date:
        raise ValueError(f"{name} must be a date or None")
    return value


def _partition(row):
    return row["source_id"], row["source_partition_season"]


def _ordered(rows):
    return sorted(rows, key=canonical_json)


def _raw(row):
    value = {
        name: _id(row[name], name)
        for name in ("raw_player_stats_id", "source_id", "ingestion_run_id")
    }
    value.update(
        source_partition_season=_season(row["source_partition_season"]),
        season=_season(row["season"]),
        week=integer(row["week"], "week", 1, 32767),
    )
    if value["season"] != value["source_partition_season"]:
        raise ValueError("RAW season disagrees with source partition")
    value.update(
        {name: _text(row[name], name) for name in ("season_type", "source_game_id", "source_team")}
    )
    value["source_player_id"] = (
        None
        if row["source_player_id"] is None
        else _text(row["source_player_id"], "source_player_id")
    )
    value.update(
        {
            name: integer(row[name], name, -(2**31) if name.endswith("yards") else 0, 2**31 - 1)
            for name in STAT_FIELDS
        }
    )
    value.update(
        source_record_hash=_hash(row["source_record_hash"], "source_record_hash"),
        first_observed_at=_utc(row["first_observed_at"], "first_observed_at"),
    )
    mode = "reference_only"
    if "raw_payload" in row:
        if not isinstance(row["raw_payload"], Mapping):
            raise ValueError(
                "Supplied raw_payload must be a mapping; omit it for reference-only mode"
            )
        # Public pure verifier preserves the accepted JSONB signed-zero compatibility.
        try:
            compatible = verify_player_stats_raw({**value, "raw_payload": row["raw_payload"]})
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError("RAW payload/projection/hash integrity mismatch") from exc
        mode = "signed_zero_compatible" if compatible else "payload_verified"
    value["hash_validation"] = mode
    value["ingested_at"] = _utc(row["ingested_at"], "ingested_at") if "ingested_at" in row else None
    return value


def _pinned(snapshots, memberships, raw_rows):
    selected, run_sources = {}, {}
    for row in _rows(snapshots, SNAPSHOT_FIELDS):
        value = dict(
            source_id=_id(row["source_id"], "source_id"),
            source_partition_season=_season(row["source_partition_season"]),
            ingestion_run_id=_id(row["ingestion_run_id"], "ingestion_run_id"),
            dataset_name=row["dataset_name"],
            status=row["status"],
            source_row_count=_id(row["source_row_count"], "source_row_count"),
        )
        if value["dataset_name"] != "player_stats_weekly" or value["status"] != "succeeded":
            raise ValueError("Selected snapshot must assert succeeded player_stats_weekly")
        key, run = _partition(value), value["ingestion_run_id"]
        if key in selected:
            raise ValueError("Duplicate or conflicting selected source partition")
        if run in run_sources and run_sources[run] != value["source_id"]:
            raise ValueError("Selected ingestion run has contradictory source ownership")
        selected[key], run_sources[run] = value, value["source_id"]
    raw, grains, hashes = {}, set(), set()
    for row in _rows(raw_rows, RAW_FIELDS):
        value = _raw(row)
        key, identity = _partition(value), value["raw_player_stats_id"]
        if key not in selected:
            raise ValueError("RAW row belongs to an unselected source partition")
        if identity in raw:
            raise ValueError("Duplicate RAW identity")
        grain = (*key, value["source_game_id"], value["source_player_id"])
        semantic = (*key, value["source_record_hash"])
        if grain in grains or semantic in hashes:
            raise ValueError("Duplicate player-game version selection or RAW semantic version")
        if (
            value["ingestion_run_id"] in run_sources
            and run_sources[value["ingestion_run_id"]] != value["source_id"]
        ):
            raise ValueError("RAW original run has contradictory source ownership")
        run_sources[value["ingestion_run_id"]] = value["source_id"]
        raw[identity] = value
        grains.add(grain)
        hashes.add(semantic)
    members, counts = {}, Counter()
    for row in _rows(memberships, MEMBERSHIP_FIELDS):
        value = {
            name: _id(row[name], name)
            for name in ("source_id", "ingestion_run_id", "raw_player_stats_id")
        }
        value["source_partition_season"] = _season(row["source_partition_season"])
        value["observed_at"] = _utc(row["observed_at"], "observed_at")
        key, identity = _partition(value), value["raw_player_stats_id"]
        if key not in selected or selected[key]["ingestion_run_id"] != value["ingestion_run_id"]:
            raise ValueError("Membership does not belong to the selected snapshot")
        if identity in members:
            raise ValueError("Duplicate observation membership")
        if identity not in raw or _partition(raw[identity]) != key:
            raise ValueError("Membership has missing or contradictory RAW identity")
        if value["observed_at"] < raw[identity]["first_observed_at"]:
            raise ValueError("Membership observation precedes first_observed_at")
        members[identity] = value
        counts[key] += 1
    if set(members) != set(raw):
        raise ValueError("RAW rows and selected memberships do not reconcile")
    for key, snapshot in selected.items():
        if counts[key] != snapshot["source_row_count"]:
            raise ValueError("Snapshot partition source_row_count does not reconcile")
    return selected, raw, members


def _mappings(values, kind):
    output, seen = [], set()
    for row in _rows(values, MAPPING_FIELDS[kind]):
        value = dict(
            external_id=_text(row["external_id"], "external_id"),
            evidence_id=_text(row["evidence_id"], "evidence_id"),
            verified=_boolean(row["verified"], "verified"),
        )
        value[f"{kind}_id"] = _id(row[f"{kind}_id"], f"{kind}_id")
        if kind == "player":
            value["namespace"] = row["namespace"]
            if value["namespace"] not in ("gsis", "espn"):
                raise ValueError("Player namespace must be gsis or espn")
            value["unaffected"] = _boolean(row["unaffected"], "unaffected")
        else:
            value["source_id"] = _id(row["source_id"], "source_id")
        if kind == "team":
            value.update({name: _date(row[name], name) for name in ("valid_from", "valid_to")})
            if (
                value["valid_from"] is not None
                and value["valid_to"] is not None
                and value["valid_from"] > value["valid_to"]
            ):
                raise ValueError("Team validity interval is reversed")
        representation = canonical_json(value)
        if representation in seen:
            raise ValueError(f"Duplicate {kind} mapping assertion")
        seen.add(representation)
        output.append(value)
    return _ordered(output)


def _mapping_groups(rows, kind):
    groups = defaultdict(list)
    for row in rows:
        key = (row["namespace"] if kind == "player" else row["source_id"], row["external_id"])
        groups[key].append(row)
    return groups


def _closure(groups, kind, seeds):
    affected = set(seeds)
    while True:
        before = len(affected)
        for rows in groups.values():
            owners = {row[f"{kind}_id"] for row in rows}
            if owners & affected:
                affected.update(owners)
        if len(affected) == before:
            return affected


def _conflicts(groups, kind):
    seeds = set()
    for rows in groups.values():
        owners = {row[f"{kind}_id"] for row in rows}
        if len(owners) > 1:
            seeds.update(owners)
    return _closure(groups, kind, seeds)


def _resolve(groups, kind, key, conflicts, affected=()):
    rows = groups.get(key, [])
    label = kind.upper()
    if not rows:
        return None, [], f"MISSING_{label}_MAPPING"
    owners = {row[f"{kind}_id"] for row in rows}
    if owners & conflicts:
        return None, [], f"CONFLICTING_{label}_IDENTITY"
    if owners & set(affected):
        return None, [], "AFFECTED_PLAYER_IDENTITY"
    if not all(row["verified"] for row in rows):
        return next(iter(owners)), rows, f"UNVERIFIED_{label}_MAPPING"
    return next(iter(owners)), rows, None


def _games(values):
    games = {}
    for row in _rows(values, GAME_FIELDS):
        value = {name: _id(row[name], name) for name in ("game_id", "home_team_id", "away_team_id")}
        value.update(
            season=_season(row["season"]),
            season_phase=row["season_phase"],
            week=integer(row["week"], "week", 0, 32767) if row["week"] is not None else None,
            kickoff_at=_utc(row["kickoff_at"], "kickoff_at"),
        )
        if value["season_phase"] not in SEASON_PHASES:
            raise ValueError("Invalid canonical season_phase")
        if value["home_team_id"] == value["away_team_id"]:
            raise ValueError("Historical game participants must be distinct")
        if value["game_id"] in games:
            raise ValueError("Duplicate canonical game metadata")
        games[value["game_id"]] = value
    return games


def _classify(row, resolved, groups, conflicts, games):
    player, player_rows, player_error, game_id, game_rows, game_error = resolved
    if row["source_player_id"] is None:
        return "ANONYMOUS_PLAYER", None
    if player_error or game_error:
        return player_error or game_error, None
    if game_id not in games:
        return "MISSING_GAME_METADATA", None
    game = games[game_id]
    team, team_rows, error = _resolve(
        groups["team"], "team", (row["source_id"], row["source_team"]), conflicts["team"]
    )
    if error:
        return error, None
    day = game["kickoff_at"].date()
    applicable = [
        m
        for m in team_rows
        if (m["valid_from"] is None or m["valid_from"] <= day)
        and (m["valid_to"] is None or day <= m["valid_to"])
    ]
    if not applicable:
        return "TEAM_MAPPING_OUT_OF_RANGE", None
    phase = SOURCE_PHASES.get(row["season_type"])
    if phase is None:
        return "UNSUPPORTED_SOURCE_PHASE", None
    if (row["season"], row["week"], phase) != (game["season"], game["week"], game["season_phase"]):
        return "SEASON_PHASE_MISMATCH", None
    if team not in (game["home_team_id"], game["away_team_id"]):
        return "GAME_TEAM_MISMATCH", None
    if phase != "regular":
        return "NONREGULAR_SEASON", None
    return None, dict(
        game_id=game_id,
        player_id=player,
        team_id=team,
        season=row["season"],
        season_phase=phase,
        week=row["week"],
        kickoff_at=game["kickoff_at"],
        **{name: row[name] for name in STAT_FIELDS},
        game_mapping_evidence_ids=sorted({m["evidence_id"] for m in game_rows}),
        player_mapping_evidence_ids=sorted({m["evidence_id"] for m in player_rows}),
        team_mapping_evidence_ids=sorted({m["evidence_id"] for m in applicable}),
    )


def adapt_pinned_player_observations(
    *,
    snapshots,
    memberships,
    raw_rows,
    game_mappings,
    player_mappings,
    team_mappings,
    games,
    mapping_provenance,
):
    """Return a reproducible retrospective subset, exclusions and reconciliation.

    All supplied inputs are validated. Ownership conflicts quarantine their whole
    supplied alias component. Canonical player-game collisions fail the call.
    Verification assertions and source completeness are not independently certified.
    """
    selected, raw, members = _pinned(snapshots, memberships, raw_rows)
    _required(mapping_provenance, PROVENANCE_FIELDS)
    provenance = {name: _text(mapping_provenance[name], name) for name in PROVENANCE_FIELDS}
    _hash(provenance["evidence_sha256"], "evidence_sha256")
    mapping_rows = {
        kind: _mappings(rows, kind)
        for kind, rows in (
            ("game", game_mappings),
            ("player", player_mappings),
            ("team", team_mappings),
        )
    }
    metadata = _games(games)
    mapping_fingerprint = build_source_record_hash(
        {
            "provenance": provenance,
            "mappings": mapping_rows,
            "games": _ordered(list(metadata.values())),
        }
    )
    groups = {kind: _mapping_groups(rows, kind) for kind, rows in mapping_rows.items()}
    conflicts = {kind: _conflicts(group, kind) for kind, group in groups.items()}
    affected = _closure(
        groups["player"],
        "player",
        {row["player_id"] for row in mapping_rows["player"] if not row["unaffected"]},
    )
    resolved, canonical_keys = {}, set()
    for identity, row in raw.items():
        player, player_rows, player_error = _resolve(
            groups["player"],
            "player",
            ("gsis", row["source_player_id"]),
            conflicts["player"],
            affected,
        )
        game_id, game_rows, game_error = _resolve(
            groups["game"], "game", (row["source_id"], row["source_game_id"]), conflicts["game"]
        )
        resolved[identity] = (player, player_rows, player_error, game_id, game_rows, game_error)
        if player is not None and game_id is not None:
            key = (game_id, player)
            if key in canonical_keys:
                raise ValueError("Canonical player-game collision across supplied observations")
            canonical_keys.add(key)
    accepted, excluded = [], []
    scope = dict(evaluation_class=EVALUATION_CLASS, research_contract_version=VERSION)
    for identity, row in sorted(raw.items()):
        member = members[identity]
        lineage = dict(
            source_id=row["source_id"],
            source_partition_season=row["source_partition_season"],
            selected_ingestion_run_id=member["ingestion_run_id"],
            raw_player_stats_id=identity,
            raw_ingestion_run_id=row["ingestion_run_id"],
            source_record_hash=row["source_record_hash"],
            hash_validation=row["hash_validation"],
            source_game_id=row["source_game_id"],
            source_player_id=row["source_player_id"],
            source_team=row["source_team"],
            source_season_type=row["season_type"],
            source_first_observed_at=row["first_observed_at"],
            source_observed_at=member["observed_at"],
            raw_ingested_at=row["ingested_at"],
            mapping_snapshot_id=provenance["mapping_snapshot_id"],
            mapping_inputs_fingerprint=mapping_fingerprint,
        )
        reason, observation = _classify(row, resolved[identity], groups, conflicts, metadata)
        if reason:
            record = {
                **lineage,
                "season": row["season"],
                "week": row["week"],
                **{name: row[name] for name in STAT_FIELDS},
                "exclusion_reason": reason,
                **scope,
            }
            excluded.append({name: record[name] for name in EXCLUDED_FIELDS})
        else:
            record = {**observation, **lineage, **scope}
            accepted.append({name: record[name] for name in ACCEPTED_FIELDS})
    accepted.sort(key=lambda row: (row["kickoff_at"], row["game_id"], row["player_id"]))
    excluded.sort(
        key=lambda row: (
            row["source_id"],
            row["source_partition_season"],
            row["selected_ingestion_run_id"],
            row["raw_player_stats_id"],
        )
    )
    reasons = Counter(row["exclusion_reason"] for row in excluded)
    modes = Counter(row["hash_validation"] for row in raw.values())
    snapshot_report = []
    for key, snapshot in sorted(selected.items()):
        accepted_count = sum(_partition(row) == key for row in accepted)
        excluded_count = sum(_partition(row) == key for row in excluded)
        snapshot_report.append(
            {
                **snapshot,
                "supplied_rows": accepted_count + excluded_count,
                "accepted_observations": accepted_count,
                "excluded_observations": excluded_count,
            }
        )
    result = dict(
        research_contract_version=VERSION,
        evaluation_class=EVALUATION_CLASS,
        accepted_observations=accepted,
        excluded_observations=excluded,
        counts=dict(
            selected_snapshots=len(selected),
            input_observations=len(raw),
            membership_rows=len(members),
            accepted_observations=len(accepted),
            excluded_observations=len(excluded),
            exclusions_by_reason={reason: reasons[reason] for reason in EXCLUSION_REASONS},
            hash_validation_counts={mode: modes[mode] for mode in HASH_VALIDATION_MODES},
        ),
        snapshots=snapshot_report,
        mapping_provenance=provenance,
        mapping_inputs_fingerprint=mapping_fingerprint,
        snapshot_reconciled=True,
        upstream_coverage="NOT_CERTIFIED",
        identity_verification="CALLER_ASSERTED",
    )
    result["research_fingerprint"] = build_source_record_hash(result)
    return result
