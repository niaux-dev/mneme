"""The committed example items: every implementation must get the same ids and hashes."""

import json

import pytest

import mneme
from mneme.schemas import schema

from conftest import CONF


def names(expected):
    return list(expected["items"])


@pytest.mark.parametrize("fmt", ["json", "parquet"])
def test_examples_read_and_match(expected, fmt):
    for name, exp in expected["items"].items():
        item = mneme.read(CONF / f"{name}.mneme.{fmt}")
        assert item.id == exp["id"], name
        assert item.record["log"][-1]["hash"] == exp["head"], name
        assert len(item.record["log"]) == exp["log"]
        assert item.n_rows == exp["rows"]
        assert list(item.data) == exp["columns"]


def test_json_and_parquet_hold_the_same_item(expected):
    for name in expected["items"]:
        a = mneme.read(CONF / f"{name}.mneme.json")
        b = mneme.read(CONF / f"{name}.mneme.parquet")
        assert (a.record, a.description, a.data) == (b.record, b.description, b.data)


def test_examples_are_current(tmp_path, expected):
    """tools/make_examples.py regenerates the committed JSON byte for byte."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_examples", CONF.parent.parent / "tools" / "make_examples.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(["--out", str(tmp_path)])
    for name in expected["items"]:
        assert (tmp_path / f"{name}.mneme.json").read_text() == (CONF / f"{name}.mneme.json").read_text(), name
    assert json.loads((tmp_path / "expected.json").read_text()) == expected


def test_examples_cover_the_model(expected):
    items = [mneme.read(CONF / f"{n}.mneme.json") for n in expected["items"]]
    assert {i.record["core"]["stage"] for i in items} == set(mneme.STAGES)
    assert {i.record["labels"]["confidentiality"]["level"] for i in items} == set(mneme.LEVELS)
    from mneme.plot import MARKS
    used = {s["mark"] for i in items for s in i.description["series"]}
    assert used >= set(MARKS) - {"contour"}


def test_json_schemas_accept_examples(expected):
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource
    reg = Registry().with_resources(
        (schema(n)["$id"].rsplit("/", 1)[-1], Resource.from_contents(schema(n))) for n in ("record", "plot", "file"))
    reg = reg.with_resources((schema(n)["$id"], Resource.from_contents(schema(n))) for n in ("record", "plot", "file"))
    v = jsonschema.Draft202012Validator(schema("file"), registry=reg)
    for name in expected["items"]:
        doc = json.loads((CONF / f"{name}.mneme.json").read_text())
        errors = list(v.iter_errors(doc))
        assert not errors, (name, [e.message for e in errors[:3]])
