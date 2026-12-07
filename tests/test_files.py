"""Item files: the record travels inside the file, and the file cannot be edited unnoticed."""

import json

import pyarrow.parquet as pq
import pytest

import mneme
from mneme import ItemError, RecordError
from mneme.item import write

from conftest import make_line


@pytest.mark.parametrize("suffix", [".mneme.json", ".mneme.parquet"])
def test_roundtrip(tmp_path, line, suffix):
    it = line.signoff("approved", by="alice")
    p = write(it, tmp_path / f"a{suffix}")
    back = mneme.read(p)
    assert (back.record, back.description, back.data) == (it.record, it.description, it.data)


def test_save_picks_format_by_size(tmp_path, line):
    assert mneme.save(line, tmp_path).name.endswith(".mneme.json")
    assert mneme.save(line, tmp_path, fmt="parquet").name.endswith(".mneme.parquet")


def test_parquet_metadata_visible_to_plain_pyarrow(tmp_path, line):
    p = write(line, tmp_path / "a.mneme.parquet")
    meta = pq.read_metadata(p).metadata
    assert json.loads(meta[b"mneme.record"])["id"] == line.id
    assert b"ARROW:schema" not in meta            # one copy of the record, not two
    t = pq.read_table(p)                           # and an Arrow reader keeps it with the table
    assert mneme.item.from_arrow(t).id == line.id


def test_bare_data_is_refused(tmp_path, line):
    """Data written without its record (e.g. a plain pyarrow export) is not an item."""
    t = mneme.item.to_arrow(line).replace_schema_metadata(None)
    pq.write_table(t, tmp_path / "bare.mneme.parquet")
    with pytest.raises(ItemError, match="separated from its record"):
        mneme.read(tmp_path / "bare.mneme.parquet")


def test_edited_data_is_detected(tmp_path, line):
    p = write(line, tmp_path / "a.mneme.json")
    d = json.loads(p.read_text())
    d["data"]["y"][1] = 2.5
    p.write_text(json.dumps(d))
    with pytest.raises(ItemError, match="does not match record id"):
        mneme.read(p)


def test_edited_record_is_detected(tmp_path, line):
    p = write(line, tmp_path / "a.mneme.json")
    d = json.loads(p.read_text())
    d["record"]["labels"]["signoffs"].append({"tag": "approved", "by": "x", "at": "2026-12-07T00:00:00Z", "seq": 1})
    p.write_text(json.dumps(d))
    with pytest.raises(RecordError):
        mneme.read(p)
    assert mneme.read(p, verify=False).id == line.id   # still inspectable


def test_unknown_file(tmp_path):
    (tmp_path / "x.mneme.json").write_text("hello")
    with pytest.raises(ItemError):
        mneme.read(tmp_path / "x.mneme.json")
    with pytest.raises(ItemError, match="suffix"):
        write(make_line(), tmp_path / "x.json")
