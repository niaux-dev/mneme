"""Items and their files: the data, its description and its record travel as one file.

An item is ``(record, description, data)``. Mneme never writes the record to a file of its own:
it is embedded in the item file (Parquet key-value metadata, or the ``record`` member of a JSON
item), and the catalogue keeps a copy keyed by the item id, so the data cannot be passed on
without its record, and a stripped or stale embedded record can be restored from the catalogue.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import plot as _plot
from . import record as _rec
from .canon import content_id, sha256_hex, table_bytes

FILE_FORMAT = "mneme/file/1"
META_FORMAT = b"mneme.format"
META_RECORD = b"mneme.record"
META_DESCRIPTION = b"mneme.description"

JSON_SUFFIX = ".mneme.json"
PARQUET_SUFFIX = ".mneme.parquet"

# Below this many table cells (rows x columns) save() writes JSON, above it Parquet.
# See docs/format.md ("JSON or Parquet") for the measurements behind the number.
JSON_MAX_CELLS = 1000


class ItemError(ValueError):
    """An item file that cannot be read, or whose content does not match its id."""


@dataclass
class Item:
    record: dict
    description: dict
    data: dict[str, list]

    @property
    def id(self) -> str:
        return self.record["id"]

    @property
    def n_rows(self) -> int:
        return len(self.data["series"])

    @property
    def n_cells(self) -> int:
        return self.n_rows * len(self.data)

    def content_id(self) -> str:
        return content_id(self.description, _plot.columns_for_hash(self.data))

    def data_hash(self) -> str:
        """Hash of the data table alone; lets the catalogue re-attach a record to bare data."""
        return "sha256:" + sha256_hex(table_bytes(_plot.columns_for_hash(self.data)))

    def verify(self) -> None:
        """Content matches the id, the plot follows the rules, and the record verifies."""
        if self.description.get("schema") != _plot.PLOT_SCHEMA:
            raise ItemError(f"unsupported content schema {self.description.get('schema')!r}")
        norm = _plot.PlotDescription.from_dict(self.description).to_dict()
        if norm != self.description:
            raise ItemError("description is not in normal form (write it with mneme)")
        _plot.validate(self.description, self.data)
        cid = self.content_id()
        if cid != self.record.get("id"):
            raise ItemError(f"content hash {cid} does not match record id {self.record.get('id')}")
        if self.record["core"].get("content_schema") != self.description["schema"]:
            raise ItemError("record core.content_schema does not match the description")
        _rec.verify(self.record)

    # Convenience wrappers around mneme.record, returning the changed item.
    def signoff(self, tag: str, *, by: str, **kw) -> Item:
        return Item(_rec.signoff(self.record, tag, by=by, **kw), self.description, self.data)

    def classify(self, level: str, groups=(), *, by: str, **kw) -> Item:
        return Item(_rec.classify(self.record, level, groups, by=by, **kw), self.description, self.data)

    def link(self, rel: str, target: str, *, by: str, **kw) -> Item:
        return Item(_rec.link(self.record, rel, target, by=by, **kw), self.description, self.data)

    def with_record(self, record: dict) -> Item:
        if record["id"] != self.id:
            raise ItemError("record belongs to another item")
        return Item(record, self.description, self.data)


def plot_item(description: _plot.PlotDescription | dict, data: dict, *, stage: str,
              producer: dict, confidentiality: dict, method: dict | str | None = None,
              sources: list[dict] | None = None,
              links: list[dict] | None = None, licence: str | None = None,
              retention: dict | None = None, title: str | None = None, by: str | None = None,
              at: str | None = None) -> Item:
    """Make a new plot item: normalise, validate, hash, and attach a fresh record."""
    if isinstance(description, dict):
        description = _plot.PlotDescription.from_dict(description)
    desc = description.to_dict()
    cols = _plot.normalise_data(data)
    _plot.validate(desc, cols)
    cid = content_id(desc, _plot.columns_for_hash(cols))
    rec = _rec.new_record(cid, type="plot", content_schema=_plot.PLOT_SCHEMA, stage=stage,
                          producer=producer, sources=sources, confidentiality=confidentiality,
                          method=method,
                          links=links, licence=licence, retention=retention,
                          title=title or description.title, by=by, at=at)
    return Item(rec, desc, cols)


# ---------------------------------------------------------------- JSON

def _indent(obj, pad: str) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False).replace("\n", "\n" + pad)


def to_json(item: Item) -> str:
    """JSON item file: record and description indented, one line per data column."""
    cols = ",\n".join(f'  "{c}": {json.dumps(v, ensure_ascii=False)}' for c, v in item.data.items())
    return (f'{{\n "mneme": "{FILE_FORMAT}",\n'
            f' "record": {_indent(item.record, " ")},\n'
            f' "description": {_indent(item.description, " ")},\n'
            f' "data": {{\n{cols}\n }}\n}}\n')


def from_json(text: str) -> Item:
    d = json.loads(text)
    if d.get("mneme") != FILE_FORMAT:
        raise ItemError(f"not a {FILE_FORMAT} JSON item")
    data = {}
    for c, v in d["data"].items():
        t = _plot.COLUMN_TYPES.get(c)
        if t == "float64":
            v = [None if x is None else float(x) for x in v]
        data[c] = v
    return Item(d["record"], d["description"], data)


# ---------------------------------------------------------------- Arrow / Parquet

def _pa():
    import pyarrow as pa
    return pa


def to_arrow(item: Item):
    """pyarrow.Table with the record and description in the schema metadata."""
    pa = _pa()
    types = {"float64": pa.float64(), "int64": pa.int64(), "utf8": pa.string(), "bool": pa.bool_()}
    fields = [pa.field(c, types[_plot.COLUMN_TYPES[c]], nullable=(c != "series")) for c in item.data]
    meta = {META_FORMAT: FILE_FORMAT.encode(),
            META_RECORD: json.dumps(item.record, ensure_ascii=False, separators=(",", ":")).encode(),
            META_DESCRIPTION: json.dumps(item.description, ensure_ascii=False, separators=(",", ":")).encode()}
    schema = pa.schema(fields, metadata=meta)
    return pa.Table.from_pydict(item.data, schema=schema)


def from_arrow(table) -> Item:
    meta = table.schema.metadata or {}
    if meta.get(META_FORMAT) != FILE_FORMAT.encode():
        raise ItemError("Arrow table carries no Mneme record (mneme.format missing): "
                        "the data has been separated from its record")
    data = {c: table.column(c).to_pylist() for c in table.column_names}
    return Item(json.loads(meta[META_RECORD]), json.loads(meta[META_DESCRIPTION]), data)


def write_parquet(item: Item, path: Path) -> None:
    """Parquet with zstd; record and description as plain key-value metadata in the footer.

    The Arrow schema is not stored (store_schema=False): the column types are fixed by the
    format, and storing it would put a second, base64 copy of the record in the footer.
    """
    import pyarrow.parquet as pq
    table = to_arrow(item)
    meta = {k.decode(): v.decode() for k, v in table.schema.metadata.items()}
    w = pq.ParquetWriter(path, table.schema.remove_metadata(), compression="zstd",
                         write_statistics=False, store_schema=False)
    try:
        w.write_table(table.replace_schema_metadata(None))
        w.add_key_value_metadata(meta)
    finally:
        w.close()


def read_parquet(path: Path) -> Item:
    import pyarrow.parquet as pq
    return from_arrow(pq.read_table(path))


# ---------------------------------------------------------------- files

def write(item: Item, path: str | Path, *, verify: bool = True) -> Path:
    """Write to path; the format follows the suffix (.mneme.json or .mneme.parquet)."""
    path = Path(path)
    if verify:
        item.verify()
    name = path.name
    if name.endswith(JSON_SUFFIX):
        path.write_text(to_json(item), encoding="utf-8")
    elif name.endswith(PARQUET_SUFFIX):
        write_parquet(item, path)
    else:
        raise ItemError(f"{path}: use a {JSON_SUFFIX} or {PARQUET_SUFFIX} suffix")
    return path


def save(item: Item, directory: str | Path, *, fmt: str | None = None) -> Path:
    """Write into directory under the item's id; JSON for small items, Parquet otherwise."""
    fmt = fmt or ("json" if item.n_cells <= JSON_MAX_CELLS else "parquet")
    stem = item.id.rsplit(":", 1)[-1][:16]
    suffix = JSON_SUFFIX if fmt == "json" else PARQUET_SUFFIX
    Path(directory).mkdir(parents=True, exist_ok=True)
    return write(item, Path(directory) / f"{stem}{suffix}")


def read(path: str | Path, *, verify: bool = True) -> Item:
    """Read an item file (format sniffed from its bytes) and, by default, verify it."""
    path = Path(path)
    with open(path, "rb") as f:
        head = f.read(4)
    if head == b"PAR1":
        item = read_parquet(path)
    elif head.lstrip()[:1] == b"{":
        item = from_json(path.read_text(encoding="utf-8"))
    else:
        raise ItemError(f"{path}: neither a Parquet nor a JSON item file")
    if verify:
        item.verify()
    return item
