"""The record (schema mneme/record/1): provenance, stage, sign-off and confidentiality of an item.

A record has three parts:

* ``core``: facts fixed when the item was made (type, stage, producer, sources, creation time).
  It never changes.
* ``labels``: what may change later (confidentiality, sign-offs, links, licence, retention).
* ``log``: the append-only list of events that produced ``labels``. Entry 0 is ``create``;
  every later change is one more entry. Each entry holds the hash of the one before it, and
  entry 0 holds the hash of the id and core, so any edit to core, labels or history shows up
  in :func:`verify`.

The record never covers the data: the item id is the content hash, so adding a sign-off or
changing the confidentiality level keeps the id.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime, timezone

from .canon import json_hash

RECORD_SCHEMA = "mneme/record/1"

STAGES = ("generated", "read", "extracted")

# How the numbers were obtained, per stage: core.method = {"name": <one of these>, "detail": <free text>}.
# A vocabulary that grows: adding a method is one more entry here (and in the Rust crate and
# docs/format.md). Extracted items must name their method; for the other stages the vocabulary is
# still empty, so they carry none yet.
METHODS = {
    "extracted": {
        "direct": "values computed from the figure's own drawing (vector coordinates through the "
                  "axis calibration); exact up to drawing precision",
        "estimated": "values estimated from how the figure looks (raster digitising, reading by eye, "
                     "a model's estimate); approximate",
    },
    "read": {},
    "generated": {},
}
LEVELS = ("open", "internal", "restricted")   # in increasing order of restriction
SOURCE_KINDS = ("item", "document", "generator", "dataset", "other")
LINK_RELS = ("derived_from", "extracted_from", "truth_of", "same_as", "supersedes", "compared_with",
             "rendered_as", "cites")
ACTIONS = ("create", "signoff", "revoke", "classify", "link", "unlink", "set")


class RecordError(ValueError):
    """A record that is malformed or does not verify."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Confidentiality:
    level: str = "internal"
    groups: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"level": self.level, "groups": sorted(set(self.groups))}


def check_confidentiality(c: dict) -> None:
    level, groups = c.get("level"), c.get("groups", [])
    if level not in LEVELS:
        raise RecordError(f"confidentiality level {level!r} not in {LEVELS}")
    if level == "open" and groups:
        raise RecordError("an open item has no access groups")
    if level != "open" and not groups:
        raise RecordError(f"a {level} item needs at least one access group")
    if groups != sorted(set(groups)):
        raise RecordError("access groups must be sorted and unique")


def empty_labels() -> dict:
    return {"confidentiality": {"level": "internal", "groups": []}, "signoffs": [], "links": [],
            "licence": None, "retention": None}


def apply(labels: dict, entry: dict) -> dict:
    """Apply one log entry to labels; returns new labels. Raises RecordError if not allowed."""
    lab = copy.deepcopy(labels)
    a, d = entry["action"], entry.get("data", {})
    if a == "create":
        lab = empty_labels()
        extra = set(d) - set(lab)
        if extra:
            raise RecordError(f"create: unknown labels {sorted(extra)}")
        lab.update(copy.deepcopy(d))
        for link_ in lab["links"]:
            if link_.get("rel") not in LINK_RELS:
                raise RecordError(f"link rel {link_.get('rel')!r} not in {LINK_RELS}")
        check_confidentiality(lab["confidentiality"])
    elif a == "signoff":
        if not d.get("tag"):
            raise RecordError("signoff needs a tag")
        if any(s["tag"] == d["tag"] and s["by"] == entry["by"] for s in lab["signoffs"]):
            raise RecordError(f"{entry['by']!r} already signed off {d['tag']!r}")
        s = {"tag": d["tag"], "by": entry["by"], "at": entry["at"], "seq": entry["seq"]}
        if d.get("role"):
            s["role"] = d["role"]
        if d.get("note"):
            s["note"] = d["note"]
        lab["signoffs"].append(s)
    elif a == "revoke":
        signer = d.get("signer", entry["by"])
        keep = [s for s in lab["signoffs"] if not (s["tag"] == d.get("tag") and s["by"] == signer)]
        if len(keep) == len(lab["signoffs"]):
            raise RecordError(f"no signoff {d.get('tag')!r} by {signer!r} to revoke")
        lab["signoffs"] = keep
    elif a == "classify":
        c = {"level": d.get("level"), "groups": d.get("groups", [])}
        check_confidentiality(c)
        lab["confidentiality"] = c
    elif a == "link":
        if d.get("rel") not in LINK_RELS:
            raise RecordError(f"link rel {d.get('rel')!r} not in {LINK_RELS}")
        link = {"rel": d["rel"], "target": d["target"]}
        if link not in lab["links"]:
            lab["links"].append(link)
    elif a == "unlink":
        link = {"rel": d.get("rel"), "target": d.get("target")}
        if link not in lab["links"]:
            raise RecordError(f"no link {link} to remove")
        lab["links"].remove(link)
    elif a == "set":
        for k in d:
            if k not in ("licence", "retention"):
                raise RecordError(f"'set' can change licence and retention, not {k!r}")
            lab[k] = d[k]
    else:
        raise RecordError(f"unknown action {a!r}")
    return lab


def _entry_hash(entry: dict) -> str:
    return json_hash({k: v for k, v in entry.items() if k != "hash"})


def anchor(record: dict) -> str:
    """Hash that log entry 0 points back to: the id and the core."""
    return json_hash({"id": record["id"], "core": record["core"]})


def check_method(stage: str, method) -> None:
    vocab = METHODS.get(stage, {})
    if method is None:
        if stage == "extracted":
            raise RecordError(f"an extracted item needs a method, one of {sorted(vocab)}")
        return
    if not isinstance(method, dict) or set(method) - {"name", "detail"}:
        raise RecordError("method is {'name': ..., 'detail': ...}")
    if method.get("name") not in vocab:
        known = sorted(vocab) or "none yet"
        raise RecordError(f"method {method.get('name')!r} is not a {stage} method ({known})")
    if "detail" in method and not isinstance(method["detail"], str):
        raise RecordError("method detail is free text")


def _method(method) -> dict | None:
    if method is None or isinstance(method, dict):
        return method
    name, _, detail = str(method).partition(":")
    return {"name": name.strip(), **({"detail": detail.strip()} if detail.strip() else {})}


def new_record(item_id: str, *, type: str, content_schema: str, stage: str, producer: dict,
               confidentiality: dict, method: dict | str | None = None, sources: list[dict] | None = None,
               links: list[dict] | None = None, licence: str | None = None,
               retention: dict | None = None, title: str | None = None,
               by: str | None = None, at: str | None = None) -> dict:
    """Make the record for a new item, with its `create` log entry."""
    if stage not in STAGES:
        raise RecordError(f"stage {stage!r} not in {STAGES}")
    if not producer.get("tool"):
        raise RecordError("producer needs a 'tool'")
    for s in sources or []:
        if s.get("kind") not in SOURCE_KINDS:
            raise RecordError(f"source kind {s.get('kind')!r} not in {SOURCE_KINDS}")
    method = _method(method)
    check_method(stage, method)
    at = at or now()
    core = {"type": type, "content_schema": content_schema, "stage": stage, "created": at,
            "producer": producer, "sources": sources or []}
    if method is not None:
        core["method"] = method
    if title:
        core["title"] = title
    labels = {"confidentiality": {"level": confidentiality.get("level"),
                                  "groups": sorted(set(confidentiality.get("groups", [])))},
              "signoffs": [], "links": links or [], "licence": licence, "retention": retention}
    rec = {"schema": RECORD_SCHEMA, "id": item_id, "core": core, "labels": {}, "log": []}
    _append(rec, "create", labels, by=by or producer["tool"], at=at)
    return rec


def _append(rec: dict, action: str, data: dict, *, by: str, at: str | None = None) -> dict:
    if action not in ACTIONS:
        raise RecordError(f"unknown action {action!r}")
    log = rec["log"]
    entry = {"seq": len(log), "at": at or now(), "by": by, "action": action, "data": data,
             "prev": log[-1]["hash"] if log else anchor(rec)}
    labels = apply(rec["labels"] if log else empty_labels(), entry)
    entry["hash"] = _entry_hash(entry)
    log.append(entry)
    rec["labels"] = labels
    return rec


def amend(rec: dict, action: str, data: dict, *, by: str, at: str | None = None) -> dict:
    """Return a copy of rec with one more log entry (signoff, revoke, classify, link, unlink, set)."""
    if action == "create":
        raise RecordError("an item is created once")
    verify(rec)
    out = copy.deepcopy(rec)
    return _append(out, action, data, by=by, at=at)


def signoff(rec: dict, tag: str, *, by: str, role: str | None = None, note: str | None = None,
            at: str | None = None) -> dict:
    data = {"tag": tag}
    if role:
        data["role"] = role
    if note:
        data["note"] = note
    return amend(rec, "signoff", data, by=by, at=at)


def classify(rec: dict, level: str, groups=(), *, by: str, at: str | None = None) -> dict:
    return amend(rec, "classify", {"level": level, "groups": sorted(set(groups))}, by=by, at=at)


def link(rec: dict, rel: str, target: str, *, by: str, at: str | None = None) -> dict:
    return amend(rec, "link", {"rel": rel, "target": target}, by=by, at=at)


def verify(rec: dict) -> None:
    """Check schema, hash chain and that labels are what the log says. Raises RecordError."""
    if rec.get("schema") != RECORD_SCHEMA:
        raise RecordError(f"not a {RECORD_SCHEMA} record: schema={rec.get('schema')!r}")
    core = rec.get("core", {})
    if core.get("stage") not in STAGES:
        raise RecordError(f"stage {core.get('stage')!r} not in {STAGES}")
    check_method(core["stage"], core.get("method"))
    log = rec.get("log", [])
    if not log or log[0].get("action") != "create":
        raise RecordError("log must start with a 'create' entry")
    prev = anchor(rec)
    labels = empty_labels()
    for i, e in enumerate(log):
        if e.get("seq") != i:
            raise RecordError(f"log entry {i} has seq {e.get('seq')!r}")
        if e.get("prev") != prev:
            raise RecordError(f"log entry {i} does not chain to the one before (or to the core)")
        if e.get("hash") != _entry_hash(e):
            raise RecordError(f"log entry {i} hash does not match its content")
        if i and e["action"] == "create":
            raise RecordError(f"log entry {i}: an item is created once")
        labels = apply(labels, e)
        prev = e["hash"]
    if labels != rec.get("labels"):
        raise RecordError("labels differ from what the log says")


def head(rec: dict) -> str:
    """Hash of the last log entry: names one exact state of the record."""
    return rec["log"][-1]["hash"]


def extends(newer: dict, older: dict) -> bool:
    """True if newer's log starts with older's whole log (same item, more history)."""
    a, b = newer["log"], older["log"]
    return newer["id"] == older["id"] and len(a) >= len(b) and \
        [e["hash"] for e in a[:len(b)]] == [e["hash"] for e in b]


def level_rank(level: str) -> int:
    return LEVELS.index(level)
