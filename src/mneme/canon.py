"""Canonical bytes and hashes, identical in every Mneme implementation.

Two things are hashed in Mneme, and both must give the same bytes in Python and Rust:

* JSON documents (plot descriptions, record parts, log entries) are serialised with the JSON
  Canonicalization Scheme, RFC 8785 (JCS): sorted keys, no whitespace, ECMAScript number format.
* Data tables are serialised column by column in the layout described in docs/format.md
  ("Content hash"), so the hash does not depend on Parquet or JSON encoding details.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from decimal import Decimal

CONTENT_DOMAIN = b"mneme/content/1\x00"


class CanonError(ValueError):
    """A value that has no canonical form (NaN, infinity, unsupported type)."""


def _number(v: float) -> str:
    """ECMAScript Number::toString for a finite double (RFC 8785, section 3.2.2.3)."""
    if not math.isfinite(v):
        raise CanonError(f"non-finite number {v!r} has no canonical JSON form")
    if v == 0:
        return "0"
    sign = "-" if v < 0 else ""
    # repr() is the shortest string that round-trips, the same digits ES uses.
    t = Decimal(repr(abs(v))).as_tuple()
    digits = "".join(map(str, t.digits)).rstrip("0") or "0"
    exp = t.exponent + (len("".join(map(str, t.digits))) - len(digits))
    k = len(digits)
    n = k + exp  # value = 0.digits * 10**n
    if k <= n <= 21:
        s = digits + "0" * (n - k)
    elif 0 < n <= 21:
        s = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        s = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        mant = digits if k == 1 else digits[0] + "." + digits[1:]
        s = f"{mant}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + s


def _utf16_key(k: str) -> bytes:
    return k.encode("utf-16-be")


def _canon(obj, out: list[str]) -> None:
    if obj is None:
        out.append("null")
    elif obj is True:
        out.append("true")
    elif obj is False:
        out.append("false")
    elif isinstance(obj, (int, float)):
        out.append(_number(float(obj)))
    elif isinstance(obj, str):
        out.append(json.dumps(obj, ensure_ascii=False))
    elif isinstance(obj, (list, tuple)):
        out.append("[")
        for i, v in enumerate(obj):
            if i:
                out.append(",")
            _canon(v, out)
        out.append("]")
    elif isinstance(obj, dict):
        out.append("{")
        for i, k in enumerate(sorted(obj, key=_utf16_key)):
            if not isinstance(k, str):
                raise CanonError(f"object key {k!r} is not a string")
            if i:
                out.append(",")
            out.append(json.dumps(k, ensure_ascii=False))
            out.append(":")
            _canon(obj[k], out)
        out.append("}")
    else:
        raise CanonError(f"type {type(obj).__name__} has no canonical JSON form")


def canonical_json(obj) -> bytes:
    """RFC 8785 canonical JSON, UTF-8 encoded."""
    out: list[str] = []
    _canon(obj, out)
    return "".join(out).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_hash(obj) -> str:
    """'sha256:<hex>' of the canonical JSON of obj."""
    return "sha256:" + sha256_hex(canonical_json(obj))


# Column types of a Mneme data table and their one-byte tags in the content hash.
TYPE_TAGS = {"float64": b"f", "int64": b"i", "utf8": b"s", "bool": b"b"}


def table_bytes(columns: list[tuple[str, str, list]]) -> bytes:
    """Canonical bytes of a data table: [(name, type, values)], values may hold None."""
    parts = [struct.pack("<Q", len(columns))]
    for name, typ, values in columns:
        nb = name.encode("utf-8")
        n = len(values)
        parts += [struct.pack("<Q", len(nb)), nb, TYPE_TAGS[typ], struct.pack("<Q", n)]
        parts.append(bytes(0 if v is None else 1 for v in values))
        if typ == "float64":
            for v in values:
                if v is not None and not math.isfinite(v):
                    raise CanonError(f"column {name!r}: non-finite value {v!r}")
            parts.append(struct.pack(f"<{n}d", *(0.0 if v is None else float(v) for v in values)))
        elif typ == "int64":
            parts.append(struct.pack(f"<{n}q", *(0 if v is None else int(v) for v in values)))
        elif typ == "bool":
            parts.append(bytes(1 if v else 0 for v in values))
        else:
            for v in values:
                b = b"" if v is None else v.encode("utf-8")
                parts += [struct.pack("<Q", len(b)), b]
    return b"".join(parts)


def content_id(description: dict, columns: list[tuple[str, str, list]]) -> str:
    """The item id: 'mneme:sha256:<hex>' over description and data, never over the record."""
    h = hashlib.sha256()
    h.update(CONTENT_DOMAIN)
    h.update(canonical_json(description))
    h.update(b"\x00")
    h.update(table_bytes(columns))
    return "mneme:sha256:" + h.hexdigest()
