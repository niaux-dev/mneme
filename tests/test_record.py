import copy

import pytest

from mneme import record as R
from mneme.record import RecordError


def test_signoff_keeps_id_and_extends_log(line):
    a = line.signoff("physics-reviewed", by="alice", role="convener")
    assert a.id == line.id
    assert [s["tag"] for s in a.record["labels"]["signoffs"]] == ["physics-reviewed"]
    assert R.extends(a.record, line.record) and not R.extends(line.record, a.record)
    b = a.signoff("approved", by="bob")
    assert len(b.record["log"]) == 3
    R.verify(b.record)


def test_several_tags_and_signers(line):
    it = line.signoff("approved", by="alice").signoff("approved", by="bob").signoff("ci", by="bot")
    assert [(s["tag"], s["by"]) for s in it.record["labels"]["signoffs"]] == \
        [("approved", "alice"), ("approved", "bob"), ("ci", "bot")]
    with pytest.raises(RecordError, match="already signed"):
        it.signoff("approved", by="alice")


def test_revoke(line):
    rec = line.signoff("approved", by="alice").record
    rec = R.amend(rec, "revoke", {"tag": "approved"}, by="alice")
    assert rec["labels"]["signoffs"] == []
    with pytest.raises(RecordError):
        R.amend(rec, "revoke", {"tag": "approved"}, by="alice")


def test_confidentiality_rules(line):
    with pytest.raises(RecordError, match="needs at least one access group"):
        line.classify("internal", [], by="x")
    with pytest.raises(RecordError, match="no access groups"):
        R.amend(line.record, "classify", {"level": "open", "groups": ["g"]}, by="x")
    with pytest.raises(RecordError, match="not in"):
        line.classify("secret", ["g"], by="x")
    it = line.classify("restricted", ["b", "a", "a"], by="x")
    assert it.record["labels"]["confidentiality"] == {"level": "restricted", "groups": ["a", "b"]}


def test_links_and_set(line):
    rec = R.link(line.record, "truth_of", "mneme:sha256:" + "1" * 64, by="x")
    rec = R.amend(rec, "set", {"licence": "CC-BY-4.0", "retention": {"until": "2030-01-01"}}, by="x")
    assert rec["labels"]["licence"] == "CC-BY-4.0"
    with pytest.raises(RecordError):
        R.amend(rec, "set", {"confidentiality": {}}, by="x")
    with pytest.raises(RecordError):
        R.link(rec, "likes", "y", by="x")
    with pytest.raises(RecordError):
        R.amend(rec, "create", {}, by="x")


@pytest.mark.parametrize("edit", [
    lambda r: r["labels"]["signoffs"].append({"tag": "approved", "by": "mallory", "at": "2026-12-07T00:00:00Z", "seq": 9}),
    lambda r: r["labels"]["confidentiality"].update(level="restricted", groups=["x"]),
    lambda r: r["core"].update(stage="read"),
    lambda r: r["core"]["producer"].update(tool="other"),
    lambda r: r.update(id="mneme:sha256:" + "0" * 64),
    lambda r: r["log"][1]["data"].update(tag="approved-by-ceo"),
    lambda r: r["log"].pop(),
    lambda r: r["log"].reverse(),
])
def test_tampering_is_detected(line, edit):
    rec = line.signoff("approved", by="alice").record
    R.verify(rec)
    bad = copy.deepcopy(rec)
    edit(bad)
    with pytest.raises(RecordError):
        R.verify(bad)


def test_new_record_checks():
    with pytest.raises(RecordError, match="stage"):
        R.new_record("i", type="plot", content_schema="s", stage="drawn", producer={"tool": "t"},
                     confidentiality={"level": "open"})
    with pytest.raises(RecordError, match="tool"):
        R.new_record("i", type="plot", content_schema="s", stage="read", producer={},
                     confidentiality={"level": "open"})
    with pytest.raises(RecordError, match="source kind"):
        R.new_record("i", type="plot", content_schema="s", stage="read", producer={"tool": "t"},
                     sources=[{"kind": "rumour"}], confidentiality={"level": "open"})


def test_method_vocabulary():
    from conftest import make_line
    with pytest.raises(RecordError, match="needs a method"):
        make_line(stage="extracted")
    with pytest.raises(RecordError, match="not a extracted method"):
        make_line(stage="extracted", method="guessed")
    with pytest.raises(RecordError, match="not a read method"):
        make_line(stage="read", method="direct")
    it = make_line(stage="extracted", method="estimated: raster, by eye")
    assert it.record["core"]["method"] == {"name": "estimated", "detail": "raster, by eye"}
    d = make_line(stage="extracted", method={"name": "direct"})
    assert d.id == it.id                       # method is provenance, not content
    assert set(R.METHODS["extracted"]) >= {"direct", "estimated"}


def test_method_is_part_of_the_verified_core():
    from conftest import make_line
    rec = copy.deepcopy(make_line(stage="extracted", method="estimated").record)
    rec["core"]["method"]["name"] = "direct"
    with pytest.raises(RecordError, match="does not chain"):
        R.verify(rec)
    del rec["core"]["method"]
    with pytest.raises(RecordError, match="needs a method"):
        R.verify(rec)
