"""Write the example items in tests/conformance/ (JSON and Parquet) and expected.json.

    python tools/make_examples.py

The examples cover every mark, every stage and every confidentiality level. Every Mneme
implementation (Python here, Rust in crates/mneme) must read them, recompute the same ids and
log hashes, and verify the records. The data are made with fixed formulas, not random numbers,
so the files only change when the format changes.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import mneme
from mneme import Axis, Panel, PlotDescription, Series
from mneme.canon import _number
from mneme.item import write

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "conformance"
T0 = "2026-12-07T09:00:00Z"
T1 = "2026-12-07T10:30:00Z"
T2 = "2026-12-08T08:15:00Z"
PERDIX = {"tool": "perdix", "version": "0.1.0"}
LYNCEUS = {"tool": "lynceus", "version": "0.1.0"}


def r(v: float, n: int = 6) -> float:
    return float(f"{v:.{n}g}")


def line_generated():
    xs = [0.1 + 0.5 * i for i in range(20)]
    desc = PlotDescription(
        kind="line", title="Hit efficiency vs threshold",
        panels=[Panel(x=Axis("threshold [ke]", "threshold", "t", "ke", lim=[0.0, 10.0]),
                      y=Axis("efficiency", "hit efficiency", "ε", "", lim=[0.8, 1.01]))],
        series=[Series("Layout B", "line", style={"color": "#1b9e77"}),
                Series("Layout D", "line", style={"color": "#d95f02", "linestyle": "--"})])
    data = {"series": [0] * 20 + [1] * 20,
            "x": xs + xs,
            "y": [r(1 - 0.15 / (1 + math.exp(4 - x))) for x in xs] +
                 [r(1 - 0.18 / (1 + math.exp(5 - x))) for x in xs]}
    return mneme.plot_item(desc, data, stage="generated", producer=PERDIX,
                           sources=[{"kind": "generator", "tool": "perdix", "version": "0.1.0", "seed": 3,
                                     "locator": {"figure": "fig01"}}],
                           confidentiality={"level": "open"}, licence="CC-BY-4.0", at=T0)


def hist_generated():
    edges = [2.4 * i for i in range(26)]
    counts = [round(200 * math.exp(-e / 20) + 350 * math.exp(-((e - 34) / 4) ** 2)) for e in edges[:-1]]
    desc = PlotDescription(
        kind="hist1d",
        panels=[Panel(x=Axis("Q [ke]", "deposited charge", "Q", "ke", lim=[0.0, 60.0]),
                      y=Axis("Entries / 2.4 ke", "entries", "N", ""))],
        series=[Series("single muons", "hist", style={"mode": "step"})])
    data = {"series": [0] * 25, "x_lo": edges[:-1], "x_hi": edges[1:], "y": counts}
    item = mneme.plot_item(desc, data, stage="generated", producer=PERDIX,
                           sources=[{"kind": "generator", "tool": "perdix", "version": "0.1.0", "seed": 7}],
                           confidentiality={"level": "open"}, licence="CC-BY-4.0", at=T0)
    return item.signoff("truth-checked", by="perdix-ci", role="automated test", at=T1)


def markers_extracted(truth_id: str):
    """An extracted plot with errors and a band, internal to two groups, signed off twice."""
    xs = [10, 20, 30, 40, 50, 60]
    desc = PlotDescription(
        kind="markers", title="Residual width vs pT",
        caption="Extracted from Fig. 7 of the test-beam note.",
        panels=[Panel(x=Axis("p_T [GeV]", "transverse momentum", "p_T", "GeV", scale="log", lim=[5.0, 100.0]),
                      y=Axis("σ(d0) [µm]", "transverse impact parameter resolution", "σ(d0)", "µm"))],
        series=[Series("data", "markers", style={"marker": "o"}),
                Series("simulation", "band", style={"alpha": 0.3})])
    y = [r(5 + 60 / x) for x in xs]
    data = {"series": [0] * 6 + [1] * 6,
            "x": xs + xs,
            "y": y + [None] * 6,
            "ey_lo": [0.4] * 6 + [None] * 6,
            "ey_hi": [0.5] * 6 + [None] * 6,
            "y_lo": [None] * 6 + [v - 0.6 for v in y],
            "y_hi": [None] * 6 + [v + 0.6 for v in y]}
    item = mneme.plot_item(
        desc, data, stage="extracted", producer={**LYNCEUS, "run": "eval-2026-12-07"},
        method={"name": "direct", "detail": "vector PDF, axes calibrated from tick labels"},
        sources=[{"kind": "document", "id": "ITK-TB-2026-004", "uri": "https://example.org/notes/ITK-TB-2026-004.pdf",
                  "hash": "sha256:" + "0" * 64, "locator": {"page": 12, "figure": "7"}}],
        confidentiality={"level": "internal", "groups": ["itk-pixel", "itk-strips"]}, at=T0)
    item = item.link("compared_with", truth_id, by="lynceus-eval", at=T1)
    item = item.signoff("extraction-reviewed", by="a.reviewer", role="tracking convener", at=T1)
    return item.signoff("approved", by="b.approver", role="project leader", note="for TDR", at=T2)


def cells_read():
    xe = [60 + 16 * i for i in range(6)]
    ye = [-5 + 6 * j for j in range(6)]
    rows = {"series": [], "x_lo": [], "x_hi": [], "y_lo": [], "y_hi": [], "z": []}
    for i in range(5):
        for j in range(5):
            rows["series"].append(0)
            rows["x_lo"].append(xe[i])
            rows["x_hi"].append(xe[i + 1])
            rows["y_lo"].append(ye[j])
            rows["y_hi"].append(ye[j + 1])
            rows["z"].append(float((i + 1) * (5 - j) * 10))
    desc = PlotDescription(
        kind="hist2d",
        panels=[Panel(x=Axis("m [GeV]", "invariant mass", "m", "GeV"), y=Axis("η", "pseudorapidity", "η", ""))],
        series=[Series("entries", "cells", style={"cmap": "viridis"})])
    item = mneme.plot_item(desc, rows, stage="read", producer={"tool": "hepdata-import", "version": "0.0.1"},
                           sources=[{"kind": "dataset", "id": "ins0000000/t3", "uri": "https://www.hepdata.net/"}],
                           confidentiality={"level": "restricted", "groups": ["itk-steering"]},
                           retention={"until": "2031-12-31", "policy": "TDR archive"}, at=T0)
    return item


def wedge_and_bar():
    desc = PlotDescription(
        kind="pie", title="Reconstruction time share",
        panels=[Panel(x=Axis(""), y=Axis(""))],
        series=[Series("time share", "wedge")])
    labels = ["seeding", "track finding", "ambiguity resolution", "clustering"]
    pie = mneme.plot_item(desc, {"series": [0] * 4, "label": labels, "y": [0.715, 0.353, 0.278, 0.243]},
                          stage="generated", producer=PERDIX, confidentiality={"level": "open"}, at=T0)
    desc = PlotDescription(
        kind="bar",
        panels=[Panel(x=Axis("layout", scale="category", categories=["A", "B", "C", "D"]),
                      y=Axis("material [X0 %]", "material budget", "x/X0", "%"))],
        series=[Series("simulation", "bar"), Series("2026", "bar")])
    bar = mneme.plot_item(desc, {"series": [0] * 4 + [1] * 4, "label": ["A", "B", "C", "D"] * 2,
                                 "y": [1.14, 28.2, 29.1, 0.678, 1.11, 33.0, 26.6, 0.777]},
                          stage="generated", producer=PERDIX, confidentiality={"level": "internal", "groups": ["daedalus-dev"]},
                          at=T0)
    bar = bar.classify("open", by="b.approver", at=T1)
    return pie, bar


def twin_and_panels():
    xs = [0.1 + 0.58 * i for i in range(18)]
    desc = PlotDescription(
        kind="twin_y",
        panels=[Panel(x=Axis("bias [V]", "bias voltage", "V", "V"),
                      y=Axis("leakage [µA]", "leakage current", "I", "µA"),
                      y2=Axis("noise [e]", "noise", "ENC", "e"))],
        series=[Series("left", "line"), Series("right", "step", y_axis="y2")])
    twin = mneme.plot_item(desc, {"series": [0] * 18 + [1] * 18, "x": xs + xs,
                                  "y": [r(56 + 2 * x) for x in xs] + [r(8.4 - 0.3 * x) for x in xs]},
                           stage="generated", producer=PERDIX, confidentiality={"level": "open"}, at=T0)
    desc = PlotDescription(
        kind="multipanel",
        panels=[Panel(x=Axis("p [GeV]"), y=Axis("σ [µm]"), label="(a)"),
                Panel(x=Axis("p [GeV]"), y=Axis("ε [%]"), label="(b)")],
        series=[Series("pitch 50 um", "line", panel=0), Series("pitch 50 um", "markers", panel=1)])
    xs = [1, 2, 4, 8]
    multi = mneme.plot_item(desc, {"series": [0] * 4 + [1] * 4, "x": xs + xs,
                                   "y": [60 + 100 / x for x in xs] + [98.5, 99.0, 99.2, 99.3]},
                            stage="generated", producer=PERDIX, confidentiality={"level": "open"}, at=T0)
    return twin, multi


# Numbers whose RFC 8785 form every implementation must reproduce.
NUMBERS = [0.0, -0.0, 1.0, -1.0, 0.1, 1.5, 100.0, 123.456, 1e21, 1e20, 1.5e21, 1e-6, 1e-7, 1.234e-7,
           5e-324, 1.7976931348623157e308, 2 ** 53, 2 ** 53 + 2, 0.000001234, 333333333.3333333,
           9007199254740993.0, 1e16, 12345678901234567890.0, -4.5e-10, 3.0e-5]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    line = line_generated()
    pie, bar = wedge_and_bar()
    twin, multi = twin_and_panels()
    items = {"line_generated": line, "hist1d_generated": hist_generated(),
             "markers_extracted": markers_extracted(line.id), "hist2d_read": cells_read(),
             "pie_generated": pie, "bar_declassified": bar, "twin_y_generated": twin,
             "multipanel_generated": multi}
    expected = {"items": {}, "numbers": [[v, _number(v)] for v in NUMBERS]}
    for name, item in items.items():
        write(item, args.out / f"{name}.mneme.json")
        write(item, args.out / f"{name}.mneme.parquet")
        expected["items"][name] = {"id": item.id, "head": item.record["log"][-1]["hash"],
                                   "log": len(item.record["log"]), "rows": item.n_rows,
                                   "columns": list(item.data)}
    (args.out / "expected.json").write_text(json.dumps(expected, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(items)} items to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
