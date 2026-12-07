import pyarrow.parquet as pq
import pytest

import mneme
from mneme import Catalogue, CatalogueError
from mneme.item import write

from conftest import CONF, make_line


@pytest.fixture
def cat(expected):
    c = Catalogue()
    for name in expected["items"]:
        c.add(CONF / f"{name}.mneme.json")
    return c


def ids(rows):
    return {r["id"] for r in rows}


def test_index_examples(cat, expected):
    assert len(cat) == len(expected["items"])
    e = {k: v["id"] for k, v in expected["items"].items()}
    assert cat.locations(e["pie_generated"])[0].endswith("pie_generated.mneme.json")
    # adding the Parquet copy adds a location, not an item
    assert cat.add(CONF / "pie_generated.mneme.parquet") == "unchanged"
    assert len(cat.locations(e["pie_generated"])) == 2


def test_search_visibility(cat, expected):
    e = {k: v["id"] for k, v in expected["items"].items()}
    public = ids(cat.search())
    assert e["markers_extracted"] not in public and e["hist2d_read"] not in public
    assert e["bar_declassified"] in public
    assert e["markers_extracted"] in ids(cat.search(viewer_groups=["itk-strips"]))
    assert e["hist2d_read"] not in ids(cat.search(viewer_groups=["itk-strips"]))
    assert len(cat.search(all_access=True)) == len(e)


def test_search_filters(cat, expected):
    e = {k: v["id"] for k, v in expected["items"].items()}
    assert ids(cat.search(stage="extracted", all_access=True)) == {e["markers_extracted"]}
    assert ids(cat.search(signoffs=["approved"], all_access=True)) == {e["markers_extracted"]}
    assert ids(cat.search(signoffs=["approved", "truth-checked"], all_access=True)) == set()
    assert ids(cat.search("charge", all_access=True)) == {e["hist1d_generated"]}
    assert ids(cat.search("pseudorapidity", all_access=True)) == {e["hist2d_read"]}
    assert ids(cat.search(source="ITK-TB-2026-004", all_access=True)) == {e["markers_extracted"]}
    assert ids(cat.search(source="perdix@7")) == {e["hist1d_generated"]}
    assert ids(cat.search(linked_to=e["line_generated"], all_access=True)) == {e["markers_extracted"]}
    assert ids(cat.search(kind="pie", producer="perdix")) == {e["pie_generated"]}
    assert ids(cat.search(method="direct", all_access=True)) == {e["markers_extracted"]}
    assert ids(cat.search(method="estimated", all_access=True)) == set()
    assert ids(cat.search("tick", all_access=True)) == {e["markers_extracted"]}   # method detail


def test_old_catalogue_is_refused(tmp_path):
    import sqlite3
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("INSERT INTO meta VALUES ('schema_version', '1')")
    con.commit()
    con.close()
    with pytest.raises(CatalogueError, match="schema 1"):
        Catalogue(db)


def test_catalogue_record_is_newer_than_file(tmp_path):
    c = Catalogue(tmp_path / "c.sqlite")
    it = make_line()
    p = write(it, tmp_path / "a.mneme.json")
    c.add(p)
    c.amend(it.id, "signoff", {"tag": "approved"}, by="alice")
    assert mneme.read(p).record["labels"]["signoffs"] == []        # file has the old record
    assert [s["tag"] for s in c.open(p).record["labels"]["signoffs"]] == ["approved"]
    assert c.search(signoffs=["approved"])[0]["id"] == it.id
    # re-adding the stale file does not roll the catalogue back
    assert c.add(p) == "unchanged"
    assert len(c.record(it.id)["log"]) == 2
    # and a newer file updates it
    newer = c.open(p).signoff("released", by="bob")
    write(newer, p)
    assert c.add(p) == "updated"
    c.close()
    assert len(Catalogue(tmp_path / "c.sqlite").record(it.id)["log"]) == 3


def test_conflicting_history_is_refused():
    c = Catalogue()
    it = make_line()
    c.add(it.signoff("approved", by="alice"))
    with pytest.raises(CatalogueError, match="conflicts"):
        c.add(it.signoff("rejected", by="mallory"))


def test_reattach_bare_data(tmp_path):
    c = Catalogue()
    it = make_line(level="internal", groups=["g"]).signoff("approved", by="alice")
    c.add(it)
    t = mneme.item.to_arrow(it).replace_schema_metadata(None)   # record stripped
    pq.write_table(t, tmp_path / "bare.parquet")
    back = c.reattach(pq.read_table(tmp_path / "bare.parquet"))
    assert back.id == it.id and back.record == it.record
    with pytest.raises(CatalogueError):
        c.reattach({"series": [0], "x": [1.0], "y": [1.0]})


def test_confidentiality_inheritance():
    c = Catalogue()
    src = make_line(level="restricted", groups=["itk"])
    c.add(src)
    derived = dict(sources=[{"kind": "item", "id": src.id}], y=(9.0, 9.0, 9.0))
    with pytest.raises(CatalogueError, match="is open but its source"):
        c.add(make_line(level="open", **derived))
    with pytest.raises(CatalogueError, match="cannot see its source"):
        c.add(make_line(level="restricted", groups=["itk", "world"], **derived))
    ok = make_line(level="restricted", groups=["itk"], **derived)
    assert c.add(ok) == "added"
    with pytest.raises(CatalogueError):
        c.amend(ok.id, "classify", {"level": "internal", "groups": ["itk"]}, by="x")
    leak = make_line(level="open", sources=[{"kind": "item", "id": src.id}], y=(8.0, 8.0, 8.0))
    assert c.add(leak, strict=False) == "added"       # explicit override


def test_same_content_other_record_conflicts():
    """Identical data and description made twice is one item; the second record is refused."""
    c = Catalogue()
    c.add(make_line())
    with pytest.raises(CatalogueError, match="conflicts"):
        c.add(make_line(stage="read"))
