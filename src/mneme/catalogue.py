"""The catalogue: a searchable index of items, and the system of record for their records.

One SQLite file. Every item is keyed by its id (the content hash), so the catalogue finds an
item's record from the data alone, wherever the file has travelled. The catalogue keeps the
newest record it has seen: a record replaces the stored one only if its log extends the stored
log (same history, more entries). A record with a different history is a conflict.

Search honours confidentiality: open items are visible to everyone, internal and restricted
items only to viewers in one of their access groups (or with ``all_access``).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import record as _rec
from .item import Item, read

SCHEMA_VERSION = 2   # 2: items.method

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL, kind TEXT, stage TEXT NOT NULL, method TEXT, level TEXT NOT NULL,
  created TEXT NOT NULL, producer TEXT NOT NULL, producer_version TEXT,
  title TEXT, n_rows INTEGER, data_hash TEXT NOT NULL, head TEXT NOT NULL, n_log INTEGER NOT NULL,
  licence TEXT, retain_until TEXT,
  record TEXT NOT NULL, description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS locations (id TEXT NOT NULL, uri TEXT NOT NULL, PRIMARY KEY (id, uri));
CREATE TABLE IF NOT EXISTS access_groups (id TEXT NOT NULL, grp TEXT NOT NULL, PRIMARY KEY (id, grp));
CREATE TABLE IF NOT EXISTS signoffs (id TEXT NOT NULL, tag TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources (id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS links (id TEXT NOT NULL, rel TEXT NOT NULL, target TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS signoffs_tag ON signoffs (tag);
CREATE INDEX IF NOT EXISTS items_data_hash ON items (data_hash);
CREATE INDEX IF NOT EXISTS sources_ref ON sources (ref);
CREATE INDEX IF NOT EXISTS links_target ON links (target);
CREATE VIRTUAL TABLE IF NOT EXISTS text USING fts5 (id UNINDEXED, body);
"""


class CatalogueError(ValueError):
    pass


def _source_ref(s: dict) -> str:
    """One searchable string per source: its id, else tool[@seed], else uri."""
    if s.get("id"):
        return str(s["id"])
    if s.get("tool"):
        return s["tool"] + (f"@{s['seed']}" if "seed" in s else "")
    return str(s.get("uri", ""))


def _text(item: Item) -> str:
    """What free-text search sees: title, kind, axes, series names, sources, tags."""
    d, core = item.description, item.record["core"]
    words = [core.get("title", ""), d.get("title", ""), d.get("caption", ""), d.get("kind", ""),
             core["stage"], core["producer"].get("tool", ""), (core.get("method") or {}).get("name", ""),
             (core.get("method") or {}).get("detail", "")]
    for p in d.get("panels", []):
        for a in ("x", "y", "y2"):
            ax = p.get(a) or {}
            words += [ax.get("label", ""), ax.get("quantity", ""), ax.get("symbol", ""), ax.get("unit", "")]
    words += [s.get("name", "") for s in d.get("series", [])]
    words += [_source_ref(s) for s in core.get("sources", [])]
    words += [s["tag"] for s in item.record["labels"]["signoffs"]]
    return " ".join(w for w in words if w)


class Catalogue:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(DDL)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        v = int(self.db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
        if v != SCHEMA_VERSION:
            raise CatalogueError(f"catalogue schema {v}, this mneme reads {SCHEMA_VERSION}")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------ write

    def add(self, item: Item | str | Path, location: str | None = None, *, strict: bool = True) -> str:
        """Index an item (or an item file). Returns 'added', 'updated', or 'unchanged'.

        With strict (default), an item may not be less confidential than an item it was made
        from, if that item is in the catalogue (see :meth:`check_inheritance`).
        """
        if not isinstance(item, Item):
            location = location or str(Path(item).resolve())
            item = read(item)
        else:
            item.verify()
        old = self.record(item.id)
        if old is not None:
            if _rec.extends(old, item.record):
                state = "unchanged"   # we already have this history (or a longer one)
                item = item.with_record(old)
            elif _rec.extends(item.record, old):
                state = "updated"
            else:
                raise CatalogueError(f"{item.id}: record history conflicts with the catalogue's")
        else:
            state = "added"
        if strict:
            problems = self.check_inheritance(item)
            if problems:
                raise CatalogueError("; ".join(problems))
        with self.db:
            if state != "unchanged":
                self._index(item)
            if location:
                self.db.execute("INSERT OR IGNORE INTO locations VALUES (?, ?)", (item.id, location))
        return state

    def _index(self, item: Item, data_hash: str | None = None) -> None:
        r, d = item.record, item.description
        core, lab = r["core"], r["labels"]
        i = item.id
        for t in ("access_groups", "signoffs", "sources", "links", "text"):
            self.db.execute(f"DELETE FROM {t} WHERE id = ?", (i,))
        self.db.execute(
            "INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (i, core["type"], d.get("kind"), core["stage"], (core.get("method") or {}).get("name"),
             lab["confidentiality"]["level"],
             core["created"], core["producer"]["tool"], core["producer"].get("version"),
             core.get("title") or d.get("title"), item.n_rows, data_hash or item.data_hash(),
             _rec.head(r), len(r["log"]),
             lab.get("licence"), (lab.get("retention") or {}).get("until"),
             json.dumps(r, ensure_ascii=False), json.dumps(d, ensure_ascii=False)))
        self.db.executemany("INSERT INTO access_groups VALUES (?, ?)",
                            [(i, g) for g in lab["confidentiality"]["groups"]])
        self.db.executemany("INSERT INTO signoffs VALUES (?, ?, ?, ?)",
                            [(i, s["tag"], s["by"], s["at"]) for s in lab["signoffs"]])
        self.db.executemany("INSERT INTO sources VALUES (?, ?, ?)",
                            [(i, s["kind"], _source_ref(s)) for s in core["sources"]])
        self.db.executemany("INSERT INTO links VALUES (?, ?, ?)",
                            [(i, link["rel"], link["target"]) for link in lab["links"]])
        self.db.execute("INSERT INTO text VALUES (?, ?)", (i, _text(item)))

    def amend(self, item_id: str, action: str, data: dict, *, by: str, at: str | None = None) -> dict:
        """Append one event (signoff, classify, link, ...) to the catalogue's record."""
        rec = self.record(item_id)
        if rec is None:
            raise CatalogueError(f"{item_id} is not in the catalogue")
        new = _rec.amend(rec, action, data, by=by, at=at)
        desc = self.description(item_id)
        row = self.db.execute("SELECT n_rows, data_hash FROM items WHERE id=?", (item_id,)).fetchone()
        stub = Item(new, desc, {"series": [0] * row["n_rows"]})  # data not needed for indexing
        if action == "classify":
            problems = self.check_inheritance(stub)
            if problems:
                raise CatalogueError("; ".join(problems))
        with self.db:
            self._index(stub, row["data_hash"])
        return new

    def check_inheritance(self, item: Item) -> list[str]:
        """Items made from catalogued items must be at least as confidential, and share their groups."""
        out = []
        lab = item.record["labels"]["confidentiality"]
        mine = _rec.level_rank(lab["level"])
        parents = [s["id"] for s in item.record["core"]["sources"] if s["kind"] == "item"]
        parents += [link["target"] for link in item.record["labels"]["links"]
                    if link["rel"] in ("derived_from", "extracted_from")]
        for pid in parents:
            p = self.record(pid)
            if p is None:
                continue
            pc = p["labels"]["confidentiality"]
            if _rec.level_rank(pc["level"]) > mine:
                out.append(f"{item.id} is {lab['level']} but its source {pid} is {pc['level']}")
            elif pc["level"] != "open" and lab["level"] == pc["level"] and \
                    not set(lab["groups"]) <= set(pc["groups"]):
                out.append(f"{item.id} opens to groups {sorted(set(lab['groups']) - set(pc['groups']))} "
                           f"that cannot see its source {pid}")
        return out

    # ------------------------------------------------------------ read

    def record(self, item_id: str) -> dict | None:
        row = self.db.execute("SELECT record FROM items WHERE id = ?", (item_id,)).fetchone()
        return None if row is None else json.loads(row[0])

    def description(self, item_id: str) -> dict | None:
        row = self.db.execute("SELECT description FROM items WHERE id = ?", (item_id,)).fetchone()
        return None if row is None else json.loads(row[0])

    def locations(self, item_id: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT uri FROM locations WHERE id = ? ORDER BY uri", (item_id,))]

    def open(self, path: str | Path) -> Item:
        """Read an item file and attach the catalogue's record if it is newer than the embedded one."""
        item = read(path)
        rec = self.record(item.id)
        if rec is not None and _rec.extends(rec, item.record):
            item = item.with_record(rec)
        return item

    def reattach(self, data) -> Item:
        """Bare data (columns dict or Arrow table) whose record was lost: find it by data hash.

        Raises CatalogueError if no item, or more than one, has exactly this data.
        """
        if hasattr(data, "to_pydict"):
            data = data.to_pydict()
        from .plot import normalise_data
        probe = Item({"id": ""}, {}, normalise_data(data))
        rows = self.db.execute("SELECT id FROM items WHERE data_hash = ?", (probe.data_hash(),)).fetchall()
        if len(rows) != 1:
            raise CatalogueError(f"{len(rows)} catalogued items have this data; cannot re-attach")
        item = Item(self.record(rows[0][0]), self.description(rows[0][0]), probe.data)
        item.verify()
        return item

    def search(self, text: str | None = None, *, kind: str | None = None, stage: str | None = None,
               method: str | None = None,
               level: str | None = None, signoffs: list[str] | tuple = (), producer: str | None = None,
               source: str | None = None, linked_to: str | None = None, viewer_groups=(),
               all_access: bool = False, limit: int = 100) -> list[dict]:
        """Find items. Every filter narrows; signoffs must all be present. Returns summary rows."""
        where, args = [], []
        if text:
            where.append("i.id IN (SELECT id FROM text WHERE text MATCH ?)")
            args.append(text)
        for col, val in (("kind", kind), ("stage", stage), ("method", method), ("level", level),
                         ("producer", producer)):
            if val is not None:
                where.append(f"i.{col} = ?")
                args.append(val)
        for tag in signoffs:
            where.append("EXISTS (SELECT 1 FROM signoffs s WHERE s.id = i.id AND s.tag = ?)")
            args.append(tag)
        if source:
            where.append("EXISTS (SELECT 1 FROM sources s WHERE s.id = i.id AND s.ref = ?)")
            args.append(source)
        if linked_to:
            where.append("(EXISTS (SELECT 1 FROM links l WHERE l.id = i.id AND l.target = ?) OR "
                         "EXISTS (SELECT 1 FROM sources s WHERE s.id = i.id AND s.ref = ?))")
            args += [linked_to, linked_to]
        if not all_access:
            groups = sorted(set(viewer_groups))
            marks = ",".join("?" * len(groups)) or "NULL"
            where.append(f"(i.level = 'open' OR EXISTS (SELECT 1 FROM access_groups g "
                         f"WHERE g.id = i.id AND g.grp IN ({marks})))")
            args += groups
        sql = ("SELECT i.id, i.type, i.kind, i.stage, i.method, i.level, i.created, i.producer, i.title, "
               "i.n_rows, i.head FROM items i")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY i.created DESC, i.id LIMIT ?"
        args.append(limit)
        out = []
        for r in self.db.execute(sql, args):
            row = dict(r)
            row["signoffs"] = sorted({s[0] for s in self.db.execute(
                "SELECT tag FROM signoffs WHERE id = ?", (r["id"],))})
            out.append(row)
        return out

    def __len__(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
