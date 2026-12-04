"""Load local verified bytes only; no provider retrieval or executable formats."""

import csv
import io
import os
import re
import stat
from hashlib import sha256
from pathlib import Path, PureWindowsPath

from .contracts import DiscoveryError, digest, ordered, require, strict_json, validate_manifest

MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
MAX_RECORDS_SCANNED = 100000
MAX_RELEVANT_RECORDS_RETAINED = 10000
MAX_CONNECTED_IDENTIFIERS = 2048
MAX_CLOSURE_ITERATIONS = 32
MAX_REPORT_EVIDENCE_RECORDS = 10000
IDENTITY_FIELDS = (
    "gsis_id",
    "espn_id",
    "historical_gsis_id",
    "pending_gsis_id",
    "corrected_gsis_id",
)
ASSERTION_FIELDS = (
    "distinct_persons",
    "supersedes_historical_pair",
    "no_additional_identity_conflict_found",
    "investigation_complete",
)


def identity_projection(record):
    """Only declared flat pair, correction or investigation-record semantics."""
    correction = any(record.get(k) not in (None, "") for k in IDENTITY_FIELDS[2:]) or any(
        k in record for k in ("distinct_persons", "supersedes_historical_pair")
    )
    supported = (
        (correction and {"historical_gsis_id", "pending_gsis_id"} <= record.keys())
        or (not correction and {"gsis_id", "espn_id"} <= record.keys())
        or (
            not correction
            and {"gsis_id", "investigation_complete", "no_additional_identity_conflict_found"}
            <= record.keys()
        )
    )
    fields = {
        k: record[k]
        for k in IDENTITY_FIELDS + ASSERTION_FIELDS + ("resolves_record_fingerprints",)
        if k in record
    }
    assertion_states = {
        k: "MISSING"
        if k not in record
        else "NULL"
        if record[k] is None
        else "TRUE"
        if record[k] is True
        else "FALSE"
        if record[k] is False
        else "MALFORMED"
        for k in ASSERTION_FIELDS
    }
    states = {}
    for name in IDENTITY_FIELDS:
        value = record.get(name)
        states[name] = (
            "MISSING"
            if name not in record
            else "NULL"
            if value is None
            else "EMPTY"
            if value == ""
            else "VALUE"
            if isinstance(value, str) and bool(value.strip())
            else "INVALID"
        )
        if name == "espn_id" and states[name] == "VALUE":
            if not value.isascii() or not value.isdigit() or int(value) <= 0:
                states[name] = "INVALID"
    return dict(
        record_type="CORRECTION"
        if correction
        else "IDENTIFIER_PAIR"
        if "espn_id" in record
        else "IDENTITY_REVIEW",
        fields=fields,
        identifier_states=states,
        assertion_states=assertion_states,
        supported=supported
        and "INVALID" not in states.values()
        and not any(v in {"NULL", "MALFORMED"} for v in assertion_states.values())
        and not any(
            isinstance(v, (dict, list))
            for k, v in record.items()
            if k != "resolves_record_fingerprints"
        )
        and (
            "resolves_record_fingerprints" not in record
            or (
                isinstance(record["resolves_record_fingerprints"], list)
                and all(
                    isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                    for v in record["resolves_record_fingerprints"]
                )
            )
        ),
    )


def record_identity(artifact_hash, locator, record_fingerprint, media_type):
    return digest(
        dict(
            artifact_sha256=artifact_hash,
            canonical_locator={
                "csv_data_record" if media_type == "text/csv" else "json_pointer": locator
            },
            record_fingerprint=record_fingerprint,
        )
    )


def record_identifiers(record):
    projection = record["identity_projection"]
    ids = dict(gsis=set(), espn=set())
    for field, state in projection["identifier_states"].items():
        if state == "VALUE":
            ids["espn" if field == "espn_id" else "gsis"].add(projection["fields"][field])
    return ids


def relevant_identity_records(evidence, seeds):
    """Exact connected matches across supported flat verified record collections."""
    ids = {k: set(v) for k, v in seeds.items()}
    found = {}
    frontier = {(k, value) for k in ids for value in ids[k]}
    visited = set()
    for _ in range(MAX_CLOSURE_ITERATIONS):
        if sum(map(len, ids.values())) > MAX_CONNECTED_IDENTIFIERS:
            break
        matches = set().union(*(evidence["identifier_index"].get(key, set()) for key in frontier))
        visited.update(frontier)
        frontier = set()
        for key in sorted(matches):
            if key in found:
                continue
            if len(found) >= MAX_RELEVANT_RECORDS_RETAINED:
                evidence["investigation_limits"].add("relevant_record_retention")
                evidence["investigation_diagnostics"].add("EVIDENCE_SCOPE_INCOMPLETE")
                return found, ids
            row = evidence["identity_records"][key]
            found[key] = row
            for namespace, values in record_identifiers(row).items():
                ids[namespace].update(values)
                frontier.update(
                    (namespace, value) for value in values if (namespace, value) not in visited
                )
        if not frontier:
            return found, ids
    evidence["investigation_limits"].add("connected_identifier_or_iteration_limit")
    evidence["investigation_diagnostics"].add("EVIDENCE_SCOPE_INCOMPLETE")
    return found, ids


def structured_records(content, media_type):
    if isinstance(content, list) and all(isinstance(r, dict) for r in content):
        return [
            (i + 1 if media_type == "text/csv" else f"/{i}", row)
            for i, row in enumerate(content[:MAX_RECORDS_SCANNED])
        ], len(content)
    if isinstance(content, dict) and any(k in content for k in IDENTITY_FIELDS):
        return [("", content)], 1
    return [], None


def local_file(root, relative):
    path = Path(relative)
    require(not path.is_absolute() and not PureWindowsPath(relative).is_absolute())
    require(not PureWindowsPath(relative).drive and ".." not in path.parts)
    require(".." not in PureWindowsPath(relative).parts)
    current = root
    for part in path.parts:
        current = current / part
        try:
            info = current.lstat()
        except OSError as exc:
            raise DiscoveryError("EVIDENCE_MISSING") from exc
        require(not stat.S_ISLNK(info.st_mode), "EVIDENCE_MISSING")
        require(not getattr(info, "st_file_attributes", 0) & 0x400, "EVIDENCE_MISSING")
    resolved = current.resolve()
    require(resolved.is_relative_to(root) and resolved.is_file(), "EVIDENCE_MISSING")
    return resolved


def opened_path(handle):
    """Resolve the opened OS object, preventing parent/reparse replacement escapes."""
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        query = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        query.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        query.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        size = query(msvcrt.get_osfhandle(handle.fileno()), buffer, len(buffer), 0)
        require(0 < size < len(buffer), "EVIDENCE_MISSING")
        value = buffer.value
        if value.startswith("\\\\?\\UNC\\"):
            value = "\\\\" + value[8:]
        elif value.startswith("\\\\?\\"):
            value = value[4:]
        return Path(value).resolve()
    return Path(f"/proc/self/fd/{handle.fileno()}").resolve(strict=True)


def read_bytes(path, root=None):
    try:
        with path.open("rb") as handle:
            require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "EVIDENCE_MISSING")
            if root is not None:
                require(opened_path(handle).is_relative_to(root), "EVIDENCE_MISSING")
            data = handle.read(MAX_ARTIFACT_BYTES + 1)
        require(len(data) <= MAX_ARTIFACT_BYTES, "EVIDENCE_CLAIM_UNSUPPORTED")
        return data
    except OSError as exc:
        raise DiscoveryError("EVIDENCE_MISSING") from exc


def parse_artifact(data, media_type):
    if media_type == "application/json":
        return strict_json(data)
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
        headers = next(reader)
        require(bool(headers) and all(headers) and len(set(headers)) == len(headers))
        records = []
        for values in reader:
            require(len(values) == len(headers))
            records.append(dict(zip(headers, values, strict=True)))
        return records
    except (StopIteration, UnicodeError, csv.Error) as exc:
        raise DiscoveryError("EVIDENCE_CLAIM_UNSUPPORTED") from exc


def record_at(content, locator, media_type):
    try:
        if media_type == "text/csv":
            require(type(locator) is int and locator >= 1, "EVIDENCE_RECORD_NOT_FOUND")
            return content[locator - 1]
        require(
            isinstance(locator, str) and (locator == "" or locator.startswith("/")),
            "EVIDENCE_RECORD_NOT_FOUND",
        )
        value = content
        for token in locator.split("/")[1:] if locator else []:
            require(
                "~" not in token.replace("~0", "").replace("~1", ""), "EVIDENCE_RECORD_NOT_FOUND"
            )
            token = token.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list):
                require(
                    token == "0"
                    or (token.isascii() and token.isdigit() and not token.startswith("0")),
                    "EVIDENCE_RECORD_NOT_FOUND",
                )
                value = value[int(token)]
            else:
                value = value[token]
        require(isinstance(value, dict), "EVIDENCE_RECORD_NOT_FOUND")
        return value
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise DiscoveryError("EVIDENCE_RECORD_NOT_FOUND") from exc


def load_evidence(manifest_path):
    path = Path(manifest_path).resolve(strict=True)
    manifest = validate_manifest(strict_json(read_bytes(path)))
    root, contents, inventory = path.parent, {}, []
    identity_records, coverage = {}, []
    require(len(manifest["artifacts"]) <= 64, "EVIDENCE_SCOPE_INCOMPLETE")
    for artifact in manifest["artifacts"]:
        file = local_file(root, artifact["relative_path"])
        data = read_bytes(file, root)
        require(sha256(data).hexdigest() == artifact["sha256"], "EVIDENCE_HASH_MISMATCH")
        contents[artifact["artifact_id"]] = parse_artifact(data, artifact["media_type"])
        inventory.append({k: v for k, v in artifact.items() if k != "relative_path"})
        collection, total = structured_records(
            contents[artifact["artifact_id"]], artifact["media_type"]
        )
        complete = total is not None and total <= MAX_RECORDS_SCANNED
        inspected = 0
        for locator, record in collection:
            identity = record_identity(
                artifact["sha256"], locator, digest(record), artifact["media_type"]
            )
            if identity not in identity_records and len(identity_records) >= MAX_RECORDS_SCANNED:
                complete = False
                break
            projection = identity_projection(record)
            complete = complete and projection["supported"]
            identity_records.setdefault(
                identity,
                dict(
                    artifact_sha256=artifact["sha256"],
                    record_locator=locator,
                    record_fingerprint=digest(record),
                    identity_projection=projection,
                ),
            )
            inspected += 1
        coverage.append(
            dict(
                artifact_id=artifact["artifact_id"],
                artifact_sha256=artifact["sha256"],
                coverage_status="COMPLETE" if complete else "INCOMPLETE",
                records_total=total,
                records_inspected=inspected,
                diagnostic=None if complete else "EVIDENCE_SCOPE_INCOMPLETE",
            )
        )
    records = {}
    for claim in manifest["claims"]:
        for ref in claim["evidence_refs"]:
            artifact = next(
                a for a in manifest["artifacts"] if a["artifact_id"] == ref["artifact_id"]
            )
            record = record_at(
                contents[ref["artifact_id"]], ref["record_locator"], artifact["media_type"]
            )
            require(digest(record) == ref["record_fingerprint"], "EVIDENCE_HASH_MISMATCH")
            require(
                all(
                    k in record and type(v) is type(record[k]) and v == record[k]
                    for k, v in ref["selected_fields"].items()
                ),
                "EVIDENCE_PROJECTION_MISMATCH",
            )
            key = digest(ref)
            identity = record_identity(
                artifact["sha256"],
                ref["record_locator"],
                ref["record_fingerprint"],
                artifact["media_type"],
            )
            # A cited nested record may be verified, but does not establish collection coverage.
            if identity not in identity_records:
                require(len(identity_records) < MAX_RECORDS_SCANNED, "EVIDENCE_SCOPE_INCOMPLETE")
                identity_records[identity] = dict(
                    artifact_sha256=artifact["sha256"],
                    record_locator=ref["record_locator"],
                    record_fingerprint=ref["record_fingerprint"],
                    identity_projection=identity_projection(record),
                )
            records[key] = dict(
                reference=ref,
                record_identity=identity,
                evidence_category=artifact["evidence_category"],
                provider=artifact["provider"],
            )
    semantic = dict(
        contract_version=manifest["contract_version"],
        review_reference=manifest["review_reference"],
        artifacts=ordered(inventory),
        claims=manifest["claims"],
        dependency_review=manifest["dependency_review"],
    )
    identifier_index = {}
    for key, record in identity_records.items():
        for namespace, values in record_identifiers(record).items():
            for value in values:
                identifier_index.setdefault((namespace, value), set()).add(key)
    return dict(
        manifest=semantic,
        records=records,
        identity_records=identity_records,
        identifier_index=identifier_index,
        investigation_limits=set(),
        investigation_diagnostics=set(),
        coverage=ordered(coverage),
        external_evidence_fingerprint=digest(
            dict(manifest=semantic, identity_records=identity_records, coverage=ordered(coverage))
        ),
    )


def supporting_records(claim, evidence, *, pending=None, historical=None, espn=None):
    """Only exact identifier-bearing structured assertions are supported in V1."""
    if claim["review_status"] != "reviewed" or claim["limitations"]:
        return set()
    ids = claim["applicable_identifiers"]
    supported = set()
    for ref in claim["evidence_refs"]:
        reference = evidence["records"][digest(ref)]
        category = reference["evidence_category"]
        record_id = reference["record_identity"]
        projection = evidence["identity_records"][record_id]["identity_projection"]
        if not projection["supported"]:
            continue
        row = projection["fields"]
        kind = claim["claim_type"]
        if kind in {"GSIS_ESPN_PAIR", "ESPN_OWNERSHIP"}:
            if (
                category in ({"E3", "E4", "E5"} if kind == "GSIS_ESPN_PAIR" else {"E4", "E5"})
                and len(ids["gsis"]) == len(ids["espn"]) == 1
                and row.get("gsis_id") == ids["gsis"][0]
                and row.get("espn_id") == ids["espn"][0]
            ):
                supported.add(record_id)
        if kind == "NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND" and category in {"E4", "E5"}:
            if (
                row.get("gsis_id") in ids["gsis"]
                and len(ids["gsis"]) == 1
                and row.get("no_additional_identity_conflict_found") is True
                and row.get("investigation_complete") is True
            ):
                supported.add(record_id)
        if kind in {"DISTINCT_PERSONS", "CONTRADICTION_RESOLUTION"} and category == "E5":
            if pending is not None and (
                row.get("historical_gsis_id") != historical
                or row.get("pending_gsis_id") != pending
                or historical == pending
                or ("corrected_gsis_id" in row and row["corrected_gsis_id"] != pending)
                or ("espn_id" in row and row["espn_id"] != espn)
            ):
                continue
            if (
                set(ids["gsis"]) == {row.get("historical_gsis_id"), row.get("pending_gsis_id")}
                and len(ids["gsis"]) == 2
                and row.get("distinct_persons") is True
            ):
                if kind == "DISTINCT_PERSONS":
                    supported.add(record_id)
                if (
                    len(ids["espn"]) == 1
                    and row.get("espn_id") == ids["espn"][0]
                    and row.get("corrected_gsis_id") == row.get("pending_gsis_id")
                    and row.get("supersedes_historical_pair") is True
                ):
                    supported.add(record_id)
    return supported


def supported_claim(claim, evidence):
    return bool(supporting_records(claim, evidence))


def direction_matches(row, *, pending, historical, espn):
    if (
        historical == pending
        or row.get("historical_gsis_id") != historical
        or row.get("pending_gsis_id") != pending
    ):
        return False
    correction = "corrected_gsis_id" in row or "supersedes_historical_pair" in row
    if correction:
        return row.get("corrected_gsis_id") == pending and row.get("espn_id") == espn
    return "espn_id" not in row or row["espn_id"] == espn
