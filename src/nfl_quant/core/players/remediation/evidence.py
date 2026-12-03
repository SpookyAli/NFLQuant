"""Load local verified bytes only; no provider retrieval or executable formats."""

import csv
import io
import os
import stat
from hashlib import sha256
from pathlib import Path, PureWindowsPath

from .contracts import DiscoveryError, digest, ordered, require, strict_json, validate_manifest

MAX_ARTIFACT_BYTES = 64 * 1024 * 1024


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
    for artifact in manifest["artifacts"]:
        file = local_file(root, artifact["relative_path"])
        data = read_bytes(file, root)
        require(sha256(data).hexdigest() == artifact["sha256"], "EVIDENCE_HASH_MISMATCH")
        contents[artifact["artifact_id"]] = parse_artifact(data, artifact["media_type"])
        inventory.append({k: v for k, v in artifact.items() if k != "relative_path"})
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
            records[key] = dict(
                reference=ref,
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
    return dict(manifest=semantic, records=records, external_evidence_fingerprint=digest(semantic))


def supported_claim(claim, evidence):
    """Only exact identifier-bearing structured assertions are supported in V1."""
    if claim["review_status"] != "reviewed" or claim["limitations"]:
        return False
    ids = claim["applicable_identifiers"]
    for ref in claim["evidence_refs"]:
        category = evidence["records"][digest(ref)]["evidence_category"]
        row = ref["selected_fields"]
        kind = claim["claim_type"]
        if kind in {"GSIS_ESPN_PAIR", "ESPN_OWNERSHIP"}:
            if (
                category in ({"E3", "E4", "E5"} if kind == "GSIS_ESPN_PAIR" else {"E4", "E5"})
                and len(ids["gsis"]) == len(ids["espn"]) == 1
                and row.get("gsis_id") == ids["gsis"][0]
                and row.get("espn_id") == ids["espn"][0]
            ):
                return True
        if kind == "NO_ADDITIONAL_IDENTITY_CONFLICT_FOUND" and category in {"E4", "E5"}:
            if (
                row.get("gsis_id") in ids["gsis"]
                and len(ids["gsis"]) == 1
                and row.get("no_additional_identity_conflict_found") is True
                and row.get("investigation_complete") is True
            ):
                return True
        if kind in {"DISTINCT_PERSONS", "CONTRADICTION_RESOLUTION"} and category == "E5":
            if (
                set(ids["gsis"]) == {row.get("historical_gsis_id"), row.get("pending_gsis_id")}
                and len(ids["gsis"]) == 2
                and row.get("distinct_persons") is True
            ):
                if kind == "DISTINCT_PERSONS":
                    return True
                if (
                    len(ids["espn"]) == 1
                    and row.get("espn_id") == ids["espn"][0]
                    and row.get("corrected_gsis_id") == row.get("pending_gsis_id")
                    and row.get("supersedes_historical_pair") is True
                ):
                    return True
    return False
