"""Lossless shared evidence in saved scoring records.

Only storage is changed. Candidate hits, conflicts, ordering, and provenance
are preserved. A reader expands references before any judgment is validated.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

FORMAT = "shared-scoring-evidence"
_REF, _OBJECT = "$trace_ref", "$trace_object"
_MIN_BYTES = 512


def share_evidence(score: dict[str, Any]) -> dict[str, Any]:
    """Intern repeated JSON values; never truncate or select evidence."""
    identities: dict[int, tuple[bytes, int]] = {}
    frequency: Counter[bytes] = Counter()
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def signature(value):
        # Hash each subtree once. Hashing the expanded JSON again at every
        # ancestor can serialize a single long retrieval trace many times.
        key = id(value)
        if key in identities:
            return identities[key]
        if isinstance(value, (dict, list, tuple)):
            mapping = isinstance(value, dict)
            digest = hashlib.sha256(b"object" if mapping else b"array")
            length = 2 + max(0, len(value) - 1)
            if mapping:
                for name in sorted(value):
                    key_digest, key_length = signature(name)
                    child_digest, child_length = signature(value[name])
                    digest.update(key_digest)
                    digest.update(child_digest)
                    length += key_length + 1 + child_length
            else:
                for child in value:
                    child_digest, child_length = signature(child)
                    digest.update(child_digest)
                    length += child_length
            result = digest.digest(), length
        else:
            literal = encoder.encode(value).encode("utf-8")
            result = hashlib.sha256(b"literal" + literal).digest(), len(literal)
        identities[key] = result
        return result

    visited = set()
    def count(value):
        if not isinstance(value, (dict, list, tuple, str)):
            return
        digest, length = signature(value)
        if length < _MIN_BYTES:
            return
        frequency[digest] += 1
        if id(value) in visited:
            return
        visited.add(id(value))
        if isinstance(value, dict):
            for item in value.values():
                count(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                count(item)

    count(score)
    repeated = {key for key, count_ in frequency.items() if count_ > 1}
    if not repeated:
        return score
    catalog: dict[str, Any] = {}

    def encode(value, *, root=False):
        if not isinstance(value, (dict, list, tuple, str)):
            return value
        fingerprint, _length = signature(value)
        shared = not root and fingerprint in repeated
        digest = fingerprint.hex() if shared else None
        if shared and digest in catalog:
            return {_REF: digest}
        if isinstance(value, dict):
            result = {key: encode(item) for key, item in value.items()}
            if set(result) in ({_REF}, {_OBJECT}):
                result = {_OBJECT: list(result.items())}
        elif isinstance(value, (list, tuple)):
            result = [encode(item) for item in value]
        else:
            result = value
        if shared:
            catalog[digest] = result
            return {_REF: digest}
        return result

    result = encode(score, root=True)
    return {"trace_format": FORMAT, "score": result, "evidence": catalog,
            "storage_policy": "lossless_shared_values_no_hit_or_context_omission"}


def expand_evidence(record: dict[str, Any]) -> dict[str, Any]:
    """Resolve the complete record, rejecting absent or cyclic evidence."""
    if record.get("trace_format") != FORMAT:
        return record
    catalog = record["evidence"]
    resolved: dict[str, Any] = {}
    active: set[str] = set()

    def decode(value):
        if isinstance(value, list):
            return [decode(item) for item in value]
        if not isinstance(value, dict):
            return value
        if set(value) == {_REF}:
            key = value[_REF]
            if key not in catalog:
                raise ValueError("missing shared scoring evidence")
            if key in active:
                raise ValueError("cyclic shared scoring evidence")
            if key not in resolved:
                active.add(key)
                resolved[key] = decode(catalog[key])
                active.remove(key)
            return resolved[key]
        if set(value) == {_OBJECT}:
            return {key: decode(item) for key, item in value[_OBJECT]}
        return {key: decode(item) for key, item in value.items()}

    result = decode(record["score"])
    if not isinstance(result, dict):
        raise ValueError("a saved score must be an object")
    return result


def read_score(path: Path) -> dict[str, Any]:
    from gzip import open as open_gzip

    path = Path(path)
    from lzma import open as open_xz

    reader = {'.gz': open_gzip, '.xz': open_xz}.get(path.suffix, open)
    with reader(path, 'rt', encoding='utf-8') as stream:
        return expand_evidence(json.load(stream))
