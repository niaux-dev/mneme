import pytest

import mneme
from mneme import Axis, Panel, PlotDescription, PlotError, Series

from conftest import make_line


def desc(*series, y2=False):
    return PlotDescription(kind="k", panels=[Panel(x=Axis("x"), y=Axis("y"), y2=Axis("z") if y2 else None)],
                           series=list(series))


def make(d, data):
    return mneme.plot_item(d, data, stage="generated", producer={"tool": "t"}, confidentiality={"level": "open"})


def test_id_depends_on_data_and_description_only():
    a = make_line()
    assert a.id.startswith("mneme:sha256:") and len(a.id) == 13 + 64
    assert make_line(level="internal", groups=["g"], stage="read").id == a.id
    assert make_line(y=(1.0, 2.0, 3.5)).id != a.id
    b = make(desc(Series("s", "markers")), {"series": [0, 0, 0], "x": [0.0, 1.0, 2.0], "y": [1.0, 2.0, 3.0]})
    assert b.id != a.id


def test_columns_normalised():
    it = make(desc(Series("s", "markers")), {"y": [1, 2], "x": [0, 1], "series": [0, 0], "ey_lo": [None, None]})
    assert list(it.data) == ["series", "x", "y"]          # canonical order, all-null column dropped
    assert it.data["x"] == [0.0, 1.0] and isinstance(it.data["x"][0], float)


@pytest.mark.parametrize("d,data,msg", [
    (desc(Series("s", "line")), {"series": [0], "x": [1.0]}, "needs column 'y'"),
    (desc(Series("s", "hist")), {"series": [0], "x": [1.0], "y": [2.0]}, "needs column 'x_lo'"),
    (desc(Series("s", "line")), {"series": [1], "x": [1.0], "y": [1.0]}, "not an index"),
    (desc(Series("s", "spline")), {"series": [0], "x": [1.0], "y": [1.0]}, "mark"),
    (desc(Series("s", "line", y_axis="y2")), {"series": [0], "x": [1.0], "y": [1.0]}, "uses y2"),
    (desc(Series("s", "markers")), {"series": [0], "x": [1.0], "y": [1.0], "ey_lo": [-1.0]}, ">= 0"),
    (desc(Series("s", "line")), {"series": [0], "x": [1.0], "y": [1.0], "w": [1.0]}, "unknown data columns"),
    (desc(Series("s", "line")), {"series": [0, 0], "x": [1.0], "y": [1.0, 2.0]}, "rows"),
    (desc(Series("s", "bar")), {"series": [0], "y": [1.0]}, "label or an x"),
    (desc(Series("s", "line", panel=3)), {"series": [0], "x": [1.0], "y": [1.0]}, "panel 3"),
])
def test_validation(d, data, msg):
    with pytest.raises(PlotError, match=msg):
        make(d, data)


def test_y2_ok():
    make(desc(Series("a", "line"), Series("b", "line", y_axis="y2"), y2=True),
         {"series": [0, 1], "x": [0.0, 0.0], "y": [1.0, 2.0]})


def test_nan_is_not_data():
    from mneme.canon import CanonError
    with pytest.raises(CanonError):
        make(desc(Series("s", "line")), {"series": [0], "x": [1.0], "y": [float("nan")]})


def test_description_roundtrip():
    d = desc(Series("s", "line", style={"color": "#000"})).to_dict()
    assert PlotDescription.from_dict(d).to_dict() == d
    assert "y2" not in d["panels"][0] and "lim" not in d["panels"][0]["x"]
