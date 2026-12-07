from __future__ import annotations

import json
from pathlib import Path

import pytest

import mneme
from mneme import Axis, Panel, PlotDescription, Series

CONF = Path(__file__).parent / "conformance"


@pytest.fixture(scope="session")
def expected() -> dict:
    return json.loads((CONF / "expected.json").read_text())


def make_line(level="open", groups=(), stage="generated", sources=None, y=(1.0, 2.0, 3.0), **kw):
    desc = PlotDescription(kind="line", panels=[Panel(x=Axis("x [mm]", unit="mm"), y=Axis("y"))],
                           series=[Series("s", "line")], title="test line")
    return mneme.plot_item(desc, {"series": [0, 0, 0], "x": [0.0, 1.0, 2.0], "y": list(y)},
                           stage=stage, producer={"tool": "pytest"}, sources=sources,
                           confidentiality={"level": level, "groups": list(groups)},
                           at="2026-12-07T00:00:00Z", **kw)


@pytest.fixture
def line():
    return make_line()
