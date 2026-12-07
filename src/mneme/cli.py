"""mneme command line: inspect, verify, convert, sign off and catalogue items."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .catalogue import Catalogue
from .item import JSON_SUFFIX, PARQUET_SUFFIX, read, write
from .schemas import NAMES, schema


def _summary(item) -> dict:
    r = item.record
    lab = r["labels"]
    return {"id": item.id, "type": r["core"]["type"], "kind": item.description.get("kind"),
            "stage": r["core"]["stage"], "method": r["core"].get("method"), "producer": r["core"]["producer"],
            "sources": r["core"]["sources"], "confidentiality": lab["confidentiality"],
            "signoffs": [f"{s['tag']} ({s['by']})" for s in lab["signoffs"]], "links": lab["links"],
            "licence": lab["licence"], "retention": lab["retention"], "rows": item.n_rows,
            "columns": list(item.data), "log": len(r["log"])}


def _files(paths: list[str]) -> list[Path]:
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(q for q in p.rglob("*") if q.name.endswith((JSON_SUFFIX, PARQUET_SUFFIX)))
        else:
            out.append(p)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mneme", description=__doc__)
    ap.add_argument("--version", action="version", version=f"mneme {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info", help="show an item's record summary")
    p.add_argument("file")
    p.add_argument("--record", action="store_true", help="print the whole record")
    p.add_argument("--catalogue", help="use the catalogue's newer record if it has one")

    p = sub.add_parser("verify", help="check content hash, plot rules and record chain")
    p.add_argument("files", nargs="+")

    p = sub.add_parser("convert", help="rewrite an item as JSON or Parquet (same id)")
    p.add_argument("src")
    p.add_argument("dst")

    p = sub.add_parser("signoff", help="add a sign-off tag to an item file (rewrites it)")
    p.add_argument("file")
    p.add_argument("tag")
    p.add_argument("--by", required=True)
    p.add_argument("--role")
    p.add_argument("--note")

    p = sub.add_parser("classify", help="set an item file's confidentiality (rewrites it)")
    p.add_argument("file")
    p.add_argument("level", choices=["open", "internal", "restricted"])
    p.add_argument("--group", action="append", default=[])
    p.add_argument("--by", required=True)

    sub.add_parser("methods", help="list the method vocabulary per stage")

    p = sub.add_parser("schema", help="print a JSON Schema")
    p.add_argument("name", choices=NAMES)

    c = sub.add_parser("catalogue", help="index and search items").add_subparsers(dest="ccmd", required=True)
    p = c.add_parser("add", help="index item files or directories")
    p.add_argument("db")
    p.add_argument("paths", nargs="+")
    p = c.add_parser("search", help="search the catalogue")
    p.add_argument("db")
    p.add_argument("text", nargs="?")
    p.add_argument("--kind")
    p.add_argument("--stage")
    p.add_argument("--method", help="how the numbers were obtained, e.g. direct, estimated")
    p.add_argument("--level")
    p.add_argument("--signoff", action="append", default=[])
    p.add_argument("--producer")
    p.add_argument("--source")
    p.add_argument("--linked-to")
    p.add_argument("--group", action="append", default=[], help="viewer's access groups")
    p.add_argument("--all-access", action="store_true")
    p.add_argument("--json", action="store_true")
    p = c.add_parser("show", help="print the catalogue's record and locations for an id")
    p.add_argument("db")
    p.add_argument("id")

    a = ap.parse_args(argv)
    if a.cmd == "info":
        item = Catalogue(a.catalogue).open(a.file) if a.catalogue else read(a.file)
        print(json.dumps(item.record if a.record else _summary(item), indent=2, ensure_ascii=False))
    elif a.cmd == "verify":
        bad = 0
        for f in _files(a.files):
            try:
                item = read(f)
                print(f"ok    {f}  {item.id}")
            except ValueError as e:
                bad += 1
                print(f"FAIL  {f}  {e}")
        return 1 if bad else 0
    elif a.cmd == "convert":
        write(read(a.src), a.dst)
    elif a.cmd == "signoff":
        write(read(a.file).signoff(a.tag, by=a.by, role=a.role, note=a.note), a.file)
    elif a.cmd == "classify":
        write(read(a.file).classify(a.level, a.group, by=a.by), a.file)
    elif a.cmd == "methods":
        from .record import METHODS
        for stage, vocab in METHODS.items():
            for name, what in vocab.items():
                print(f"{stage:10s} {name:10s} {what}")
            if not vocab:
                print(f"{stage:10s} {'-':10s} (none yet)")
    elif a.cmd == "schema":
        print(json.dumps(schema(a.name), indent=2))
    elif a.cmd == "catalogue":
        cat = Catalogue(a.db)
        if a.ccmd == "add":
            for f in _files(a.paths):
                print(f"{cat.add(f):9s} {f}")
        elif a.ccmd == "search":
            rows = cat.search(a.text, kind=a.kind, stage=a.stage, method=a.method, level=a.level, signoffs=a.signoff,
                              producer=a.producer, source=a.source, linked_to=a.linked_to,
                              viewer_groups=a.group, all_access=a.all_access)
            if a.json:
                print(json.dumps(rows, indent=2))
            for r in rows if not a.json else []:
                tags = ",".join(r["signoffs"]) or "-"
                stage = r["stage"] + (f"/{r['method']}" if r["method"] else "")
                print(f"{r['id'][13:29]}  {r['kind'] or '-':12s} {stage:19s} {r['level']:10s} "
                      f"{tags:24s} {r['title'] or ''}")
        elif a.ccmd == "show":
            rec = cat.record(a.id)
            if rec is None:
                print(f"{a.id}: not in the catalogue", file=sys.stderr)
                return 1
            print(json.dumps({"record": rec, "locations": cat.locations(a.id)}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
