"""Strict canonical status domains and deterministic player provenance."""

from datetime import UTC, datetime

from nfl_quant.ingestion.hashing import build_source_record_hash

VERSION = "player_availability_v1"
REPORT = {k: k for k in ("out", "questionable", "doubtful", "note")}
PRACTICE = {
    "did not participate in practice": "did_not_participate",
    "limited participation in practice": "limited",
    "full participation in practice": "full",
    "note": "note",
}
STATE_FIELDS = (
    "report_primary_injury",
    "report_secondary_injury",
    "report_status",
    "practice_primary_injury",
    "practice_secondary_injury",
    "practice_status",
)


def clean(value):
    return value.strip() or None if value is not None else None


def status(value, *, practice=False):
    value = clean(value)
    if value is None:
        return None
    domain = PRACTICE if practice else REPORT
    try:
        return domain[value.casefold()]
    except KeyError as exc:
        raise ValueError(f"Unknown injury status: {value!r}") from exc


def canonical_fields(row):
    return {
        k: v.astimezone(UTC) if isinstance(v, datetime) else v
        for k, v in row.items()
        if k not in {"source_fingerprint", "created_at", "updated_at"}
    }


def fingerprint(row):
    return build_source_record_hash(canonical_fields(row))


def player_row(base, source, player_id, basis):
    row = dict(
        base,
        player_id=player_id,
        gsis_id=source["gsis_id"],
        feature_version=VERSION,
        canonical_position=clean(source["position"]),
        source_time_basis=basis,
        source_partition_season=source["source_partition_season"],
        source_modified_at=source["date_modified"],
        source_first_observed_at=source["first_observed_at"],
        source_record_hash=source["source_record_hash"],
    )
    row.update({k: clean(source[k]) for k in STATE_FIELDS})
    row["report_status"] = status(source["report_status"])
    row["practice_status"] = status(source["practice_status"], practice=True)
    row["source_fingerprint"] = fingerprint(row)
    return row
