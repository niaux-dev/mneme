"""Measure JSON vs Parquet item sizes, for docs/format.md ("JSON or Parquet").

    python tools/sizes.py            # markdown table on stdout

Items are line plots with 2 series and n points each; values are full-precision doubles
(worst case for JSON) or rounded to 4 significant digits (typical for extracted values).
"""

from __future__ import annotations

import random
import tempfile
import time
from pathlib import Path

import mneme
from mneme import Axis, Panel, PlotDescription, Series
from mneme.item import write

ROWS = (10, 50, 100, 250, 500, 1000, 5000, 50000)


def item(n: int, digits: int | None):
    rng = random.Random(n)
    xs = [i / n for i in range(n)]

    def v():
        y = rng.gauss(10, 3)
        return float(f"{y:.{digits}g}") if digits else y

    desc = PlotDescription(kind="line", panels=[Panel(x=Axis("x"), y=Axis("y"))],
                           series=[Series("a", "line"), Series("b", "line")])
    return mneme.plot_item(desc, {"series": [0] * n + [1] * n, "x": xs + xs, "y": [v() for _ in range(2 * n)]},
                           stage="generated", producer={"tool": "sizes"}, confidentiality={"level": "open"},
                           at="2026-12-07T00:00:00Z")


def main() -> None:
    print("| points | cells | JSON (full) | Parquet (full) | JSON (4 digits) | Parquet (4 digits) | read JSON / Parquet (ms, full) |")
    print("|---:|---:|---:|---:|---:|---:|---:|")
    with tempfile.TemporaryDirectory() as d:
        for n in ROWS:
            sizes, times = [], []
            for digits in (None, 4):
                it = item(n, digits)
                for suf in (".mneme.json", ".mneme.parquet"):
                    p = Path(d) / f"x{suf}"
                    write(it, p)
                    sizes.append(p.stat().st_size)
                    if digits is None:
                        t = time.perf_counter()
                        mneme.read(p, verify=False)
                        times.append((time.perf_counter() - t) * 1e3)
            cells = 2 * n * 3
            kb = [f"{s / 1024:.1f} KB" for s in sizes]
            print(f"| {2 * n} | {cells} | {kb[0]} | {kb[1]} | {kb[2]} | {kb[3]} | {times[0]:.1f} / {times[1]:.1f} |")


if __name__ == "__main__":
    main()
