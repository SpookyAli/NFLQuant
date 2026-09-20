"""Read-only source identity and raw revision preparation."""

from nfl_quant.ingestion.nflverse.depth_chart_contract import scalar_text


def prepare_sources(raw_rows, mappings, external_ids, players):
    """Select current source revisions per player/position; never merge identities.

    Names distinguish anonymous raw records only, not canonical players. Raw removal
    is not inferred from a later incomplete ingestion. Corrections for a known player
    replace that player's earlier position record. Conflicting QB1 players stay ambiguous.
    """
    teams = {(r["source_id"], r["external_id"]): r for r in mappings}
    identities = {(r["namespace"], r["external_id"]): r["player_id"] for r in external_ids}
    if len(teams) != len(mappings) or len(identities) != len(external_ids):
        raise ValueError("Duplicate external identity mappings")
    latest = {}
    for source in raw_rows:
        row = dict(source)
        code = row.get("club_code") if row["source_era"] == "weekly" else row.get("team")
        mapping = teams.get((row["source_id"], code))
        if mapping is None:
            raise ValueError(f"Unmapped depth-chart team: {code}")
        row["team_id"] = mapping["team_id"]
        row["valid_from"], row["valid_to"] = mapping["valid_from"], mapping["valid_to"]
        ids = [
            (kind, scalar_text(row.get(field)))
            for kind, field in (("gsis", "gsis_id"), ("espn", "espn_id"))
        ]
        mapped = {identities[key] for key in ids if key[1] and key in identities}
        if len(mapped) > 1 or not mapped.issubset(players):
            raise ValueError(f"Conflicting or absent canonical player: {ids}")
        row["player_id"] = next(iter(mapped), None)
        identity = (
            ("player", row["player_id"])
            if mapped
            else ("raw", *[value for _, value in ids], row.get("full_name", row.get("player_name")))
        )
        if row["source_era"] == "weekly":
            grain = (
                row["season"],
                row["week"],
                row["game_type"],
                row["formation"],
                row["depth_position"],
            )
        else:
            grain = (row["snapshot_at"], row["pos_abb"], row["pos_slot"])
        key = (row["source_id"], row["source_partition_season"], row["team_id"], identity, grain)
        rank = (row["observed_at"], row["ingested_at"], row["raw_depth_chart_id"])
        if key not in latest or rank > latest[key][0]:
            latest[key] = (rank, row)
    return [item[1] for item in latest.values()]


def check_mapping_date(row, kickoff):
    day = kickoff.date()
    if (row.get("valid_from") and day < row["valid_from"]) or (
        row.get("valid_to") and day > row["valid_to"]
    ):
        raise ValueError("Depth-chart team mapping is invalid at target kickoff")
