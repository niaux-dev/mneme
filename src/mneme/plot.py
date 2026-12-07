"""The plot data model (schema mneme/plot/1): a description plus one long-format data table.

A plot is what was drawn, not how: axes, panels and series in the description, and every
plotted number in one table with one row per point, bin, cell or wedge. The same model holds a
plot that a generator made, one read from a published data table, and one extracted from a
figure.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

PLOT_SCHEMA = "mneme/plot/1"

SCALES = ("linear", "log", "category")

# What a series is drawn as. The mark decides which data columns its rows must fill.
MARKS = {
    "line": ("x", "y"),          # polyline through (x, y)
    "step": ("x", "y"),          # step line, x = step edges
    "markers": ("x", "y"),       # points, optionally with ex_*/ey_* errors
    "hist": ("x_lo", "x_hi", "y"),   # 1D bins [x_lo, x_hi) with content y
    "band": ("x", "y_lo", "y_hi"),   # filled band between y_lo and y_hi along x
    "bar": ("y",),               # bars at category `label` or at x, height y
    "cells": ("x_lo", "x_hi", "y_lo", "y_hi", "z"),  # 2D bins / matrix cells with value z
    "contour": ("x", "y", "z"),  # z sampled on a grid, drawn as contours
    "wedge": ("label", "y"),     # pie wedge `label` with value y
}

# Data columns in canonical order, with their types. `series` is always present; the others
# are present only if some row uses them. ex_*/ey_* are error magnitudes (>= 0) below and above.
COLUMNS = (
    ("series", "int64"),
    ("label", "utf8"),
    ("x", "float64"),
    ("x_lo", "float64"),
    ("x_hi", "float64"),
    ("y", "float64"),
    ("y_lo", "float64"),
    ("y_hi", "float64"),
    ("z", "float64"),
    ("ex_lo", "float64"),
    ("ex_hi", "float64"),
    ("ey_lo", "float64"),
    ("ey_hi", "float64"),
)
COLUMN_TYPES = dict(COLUMNS)
COLUMN_ORDER = [c for c, _ in COLUMNS]


class PlotError(ValueError):
    """A plot description or data table that breaks the mneme/plot/1 rules."""


@dataclass
class Axis:
    label: str = ""                 # as printed, e.g. "Q [ke]"
    quantity: str | None = None     # what is measured, e.g. "deposited charge"
    symbol: str | None = None       # e.g. "Q"
    unit: str | None = None         # e.g. "ke"; "" for dimensionless
    scale: str = "linear"           # linear | log | category
    lim: list[float] | None = None  # [lo, hi] as drawn, if known
    categories: list[str] | None = None  # category axes: tick labels in order


@dataclass
class Panel:
    x: Axis = field(default_factory=Axis)
    y: Axis = field(default_factory=Axis)
    y2: Axis | None = None          # right-hand y axis (twin plots)
    label: str | None = None        # e.g. "(a)"


@dataclass
class Series:
    name: str
    mark: str
    panel: int = 0
    y_axis: str = "y"               # "y" or "y2"
    style: dict = field(default_factory=dict)  # optional drawing hints: color, linestyle, ...


@dataclass
class PlotDescription:
    kind: str                       # free-form plot kind, e.g. "hist1d", "ratio", "pie"
    panels: list[Panel] = field(default_factory=lambda: [Panel()])
    series: list[Series] = field(default_factory=list)
    title: str | None = None
    caption: str | None = None
    extra: dict = field(default_factory=dict)  # producer-specific, still hashed

    def to_dict(self) -> dict:
        d = {"schema": PLOT_SCHEMA, **asdict(self)}
        return _drop_none(d)

    @classmethod
    def from_dict(cls, d: dict) -> PlotDescription:
        if d.get("schema") != PLOT_SCHEMA:
            raise PlotError(f"not a {PLOT_SCHEMA} description: schema={d.get('schema')!r}")

        def axis(a):
            return None if a is None else Axis(**a)

        unknown = set(d) - {"schema", "kind", "panels", "series", "title", "caption", "extra"}
        if unknown:
            raise PlotError(f"unknown description fields {sorted(unknown)}")
        try:
            return cls._from_dict(d, axis)
        except TypeError as e:
            raise PlotError(f"bad description: {e}") from None

    @classmethod
    def _from_dict(cls, d: dict, axis) -> PlotDescription:
        panels = [Panel(x=axis(p.get("x", {})), y=axis(p.get("y", {})), y2=axis(p.get("y2")),
                        label=p.get("label")) for p in d.get("panels", [])]
        series = [Series(**s) for s in d.get("series", [])]
        return cls(kind=d["kind"], panels=panels, series=series, title=d.get("title"),
                   caption=d.get("caption"), extra=d.get("extra", {}))


def _drop_none(obj):
    """Leave out unset optional fields, so the JSON (and its hash) has one spelling."""
    if isinstance(obj, dict):
        return {k: _drop_none(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_drop_none(v) for v in obj]
    return obj


def normalise_data(data: dict) -> dict[str, list]:
    """Columns in canonical order, as plain lists; all-null optional columns dropped."""
    unknown = set(data) - set(COLUMN_TYPES)
    if unknown:
        raise PlotError(f"unknown data columns {sorted(unknown)}; allowed: {COLUMN_ORDER}")
    if "series" not in data:
        raise PlotError("data needs a 'series' column (index into description.series)")
    cols = {c: list(data[c]) for c in COLUMN_ORDER if c in data}
    n = len(cols["series"])
    for c, v in cols.items():
        if len(v) != n:
            raise PlotError(f"column {c!r} has {len(v)} rows, 'series' has {n}")
    out = {}
    for c, v in cols.items():
        if c != "series" and all(x is None for x in v):
            continue
        t = COLUMN_TYPES[c]
        if t == "float64":
            v = [None if x is None else float(x) for x in v]
        elif t == "int64":
            v = [None if x is None else int(x) for x in v]
        out[c] = v
    return out


def validate(desc: dict, data: dict[str, list]) -> None:
    """Check a description (dict form) and its normalised data against the plot rules."""
    d = PlotDescription.from_dict(desc)
    if not d.panels:
        raise PlotError("a plot needs at least one panel")
    for p in d.panels:
        for name in ("x", "y", "y2"):
            a = getattr(p, name)
            if a is None:
                continue
            if a.scale not in SCALES:
                raise PlotError(f"axis scale {a.scale!r} not in {SCALES}")
            if a.lim is not None and len(a.lim) != 2:
                raise PlotError("axis lim must be [lo, hi]")
    for i, s in enumerate(d.series):
        if s.mark not in MARKS:
            raise PlotError(f"series {i} ({s.name!r}): mark {s.mark!r} not in {sorted(MARKS)}")
        if not 0 <= s.panel < len(d.panels):
            raise PlotError(f"series {i} ({s.name!r}): panel {s.panel} does not exist")
        if s.y_axis not in ("y", "y2"):
            raise PlotError(f"series {i}: y_axis must be 'y' or 'y2'")
        if s.y_axis == "y2" and d.panels[s.panel].y2 is None:
            raise PlotError(f"series {i} ({s.name!r}) uses y2 but panel {s.panel} has none")
    names = list(data)
    if not names or names[0] != "series":
        raise PlotError("data needs a 'series' column, first")
    unknown = [c for c in names if c not in COLUMN_TYPES]
    if unknown:
        raise PlotError(f"unknown data columns {unknown}")
    if names != [c for c in COLUMN_ORDER if c in data]:
        raise PlotError("data columns are not in canonical order")
    n = len(data["series"])
    for c in names[1:]:
        if len(data[c]) != n:
            raise PlotError(f"column {c!r} has {len(data[c])} rows, 'series' has {n}")
        if all(v is None for v in data[c]):
            raise PlotError(f"column {c!r} is all null (leave it out)")
    ns = len(d.series)
    for r, si in enumerate(data["series"]):
        if si is None or not 0 <= si < ns:
            raise PlotError(f"row {r}: series {si!r} is not an index into {ns} series")
    for c in ("ex_lo", "ex_hi", "ey_lo", "ey_hi"):
        for r, v in enumerate(data.get(c, [])):
            if v is not None and v < 0:
                raise PlotError(f"row {r}: {c} is an error magnitude and must be >= 0")
    for r, si in enumerate(data["series"]):
        mark = d.series[si].mark
        need = MARKS[mark]
        if mark == "bar":
            if data.get("label", [None] * (r + 1))[r] is None and data.get("x", [None] * (r + 1))[r] is None:
                raise PlotError(f"row {r}: bar rows need a label or an x")
        for c in need:
            if c not in data or data[c][r] is None:
                raise PlotError(f"row {r}: series {si} is drawn as {mark!r} and needs column {c!r}")


def columns_for_hash(data: dict[str, list]) -> list[tuple[str, str, list]]:
    return [(c, COLUMN_TYPES[c], data[c]) for c in COLUMN_ORDER if c in data]
