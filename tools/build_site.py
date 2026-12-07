"""Build the Mneme site (GitHub Pages): the data model at a glance and the example items.

    python tools/build_site.py --out _site/ --commit "$GITHUB_SHA" --run-url "$RUN_URL"

Needs the `mneme` Python package (pip install .). The look is shared with the other Daedalus
component sites. Every example in tests/conformance is redrawn from its data table alone, next
to its record: stage, confidentiality, sign-offs, sources and the log.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path

import mneme
from mneme.schemas import NAMES, schema

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "site" / "assets"
EXAMPLES = ROOT / "tests" / "conformance"
REPO = "https://github.com/niaux-dev/mneme"
PALETTE = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e", "#e6ab02"]


def _e(s) -> str:
    return html.escape(str(s))


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ plot redraw

def _range(vals, log):
    vals = [v for v in vals if v is not None and (v > 0 or not log)]
    if not vals:
        return (0.0, 1.0)
    lo, hi = min(vals), max(vals)
    if log:
        lo, hi = math.log10(lo), math.log10(hi)
    if hi == lo:
        hi = lo + 1
    pad = 0.05 * (hi - lo)
    return lo - pad, hi + pad


def draw(item: mneme.Item, w: int = 300, h: int = 200) -> str:
    """A small SVG of the item, drawn from the data table only (no styling from the producer)."""
    d, data = item.description, item.data
    n = item.n_rows
    col = lambda c: data.get(c, [None] * n)  # noqa: E731
    panels = d["panels"]
    ph = h / len(panels)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" class="plot">']
    for pi, p in enumerate(panels):
        rows = [r for r in range(n) if d["series"][data["series"][r]]["panel"] == pi]
        marks = {d["series"][data["series"][r]]["mark"] for r in rows}
        x0, y0, pw, hh = 34, pi * ph + 8, w - 44, ph - 26
        out.append(f'<rect x="{x0}" y="{_n(y0)}" width="{pw}" height="{_n(hh)}" class="frame"/>')
        if p.get("label"):
            out.append(f'<text x="{x0 + 4}" y="{_n(y0 + 12)}" class="lab">{_e(p["label"])}</text>')
        out.append(f'<text x="{x0 + pw / 2}" y="{_n(y0 + hh + 14)}" class="ax">{_e(p["x"].get("label", ""))}</text>')
        if "wedge" in marks:
            vals = [(col("label")[r], col("y")[r]) for r in rows]
            tot = sum(v for _, v in vals) or 1
            cx, cy, rad, a = x0 + pw / 2, y0 + hh / 2, hh / 2 - 4, -math.pi / 2
            for i, (lab, v) in enumerate(vals):
                b = a + 2 * math.pi * v / tot
                large = 1 if b - a > math.pi else 0
                out.append(f'<path d="M{_n(cx)} {_n(cy)} L{_n(cx + rad * math.cos(a))} {_n(cy + rad * math.sin(a))} '
                           f'A{_n(rad)} {_n(rad)} 0 {large} 1 {_n(cx + rad * math.cos(b))} {_n(cy + rad * math.sin(b))} Z" '
                           f'fill="{PALETTE[i % 6]}" stroke="var(--paper)"><title>{_e(lab)}: {v}</title></path>')
                a = b
            continue
        xlog = p["x"].get("scale") == "log"
        cats = p["x"].get("categories") or sorted({col("label")[r] for r in rows if col("label")[r] is not None})
        xs = [v for c in ("x", "x_lo", "x_hi") for v in (col(c)[r] for r in rows)]
        xr = _range(xs, xlog) if any(v is not None for v in xs) else (-0.5, len(cats) - 0.5)

        def ylims(axis):
            sel = [r for r in rows if d["series"][data["series"][r]]["y_axis"] == axis]
            vals = [v for c in ("y", "y_lo", "y_hi") for v in (col(c)[r] for r in sel)]
            if any(m in marks for m in ("hist", "bar")):
                vals.append(0.0)
            return _range(vals, p.get(axis, {}).get("scale") == "log" if p.get(axis) else False)

        yr = {"y": ylims("y"), "y2": ylims("y2") if p.get("y2") else None}

        def X(v):
            v = math.log10(v) if xlog else v
            return x0 + (v - xr[0]) / (xr[1] - xr[0]) * pw

        def Y(v, axis="y"):
            lo, hi = yr[axis]
            v = math.log10(v) if p.get(axis, {}).get("scale") == "log" else v
            return y0 + hh - (v - lo) / (hi - lo) * hh

        if "cells" in marks:
            zs = [col("z")[r] for r in rows]
            zlo, zhi = min(zs), max(zs)
            yr["y"] = _range([v for c in ("y_lo", "y_hi") for v in (col(c)[r] for r in rows)], False)
            for r in rows:
                t = (col("z")[r] - zlo) / ((zhi - zlo) or 1)
                xa, xb, ya, yb = X(col("x_lo")[r]), X(col("x_hi")[r]), Y(col("y_hi")[r]), Y(col("y_lo")[r])
                out.append(f'<rect x="{_n(xa)}" y="{_n(ya)}" width="{_n(xb - xa)}" height="{_n(yb - ya)}" '
                           f'fill="var(--accent)" fill-opacity="{_n(0.08 + 0.9 * t)}"/>')
        for si, s in enumerate(d["series"]):
            sr = [r for r in rows if data["series"][r] == si]
            if not sr or s["mark"] == "cells":
                continue
            c, ax = PALETTE[si % 6], s["y_axis"]
            if s["mark"] in ("line", "step", "contour"):
                pts = [(X(col("x")[r]), Y(col("y")[r], ax)) for r in sr]
                if s["mark"] == "step":
                    pts = [q for a, b in zip(pts, pts[1:] + [pts[-1]]) for q in (a, (b[0], a[1]))]
                out.append(f'<polyline points="{" ".join(f"{_n(a)},{_n(b)}" for a, b in pts)}" fill="none" '
                           f'stroke="{c}" stroke-width="1.5"/>')
            elif s["mark"] == "markers":
                for r in sr:
                    x, y = X(col("x")[r]), Y(col("y")[r], ax)
                    lo, hi = col("ey_lo")[r], col("ey_hi")[r]
                    if lo is not None or hi is not None:
                        out.append(f'<line x1="{_n(x)}" x2="{_n(x)}" y1="{_n(Y(col("y")[r] - (lo or 0), ax))}" '
                                   f'y2="{_n(Y(col("y")[r] + (hi or 0), ax))}" stroke="{c}"/>')
                    out.append(f'<circle cx="{_n(x)}" cy="{_n(y)}" r="2.4" fill="{c}"/>')
            elif s["mark"] == "band":
                top = [(X(col("x")[r]), Y(col("y_hi")[r], ax)) for r in sr]
                bot = [(X(col("x")[r]), Y(col("y_lo")[r], ax)) for r in reversed(sr)]
                out.append(f'<polygon points="{" ".join(f"{_n(a)},{_n(b)}" for a, b in top + bot)}" '
                           f'fill="{c}" fill-opacity="0.3"/>')
            elif s["mark"] == "hist":
                for r in sr:
                    xa, xb, y = X(col("x_lo")[r]), X(col("x_hi")[r]), Y(col("y")[r], ax)
                    out.append(f'<rect x="{_n(xa)}" y="{_n(y)}" width="{_n(xb - xa)}" height="{_n(Y(0.0, ax) - y)}" '
                               f'fill="{c}" fill-opacity="0.35" stroke="{c}" stroke-width="0.8"/>')
            elif s["mark"] == "bar":
                nser = len({d["series"][data["series"][r]]["name"] for r in rows})
                bw = pw / max(1, len(cats)) / (nser + 1)
                for r in sr:
                    lab = col("label")[r]
                    xc = x0 + (cats.index(lab) + 0.5) / len(cats) * pw if lab in cats else X(col("x")[r])
                    xa = xc - nser * bw / 2 + si * bw
                    y = Y(col("y")[r], ax)
                    out.append(f'<rect x="{_n(xa)}" y="{_n(y)}" width="{_n(bw)}" height="{_n(Y(0.0, ax) - y)}" fill="{c}"/>')
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------ page

def _chips(item: mneme.Item) -> str:
    core, lab = item.record["core"], item.record["labels"]
    conf = lab["confidentiality"]
    level = f'<span class="chip lvl-{conf["level"]}">{_e(conf["level"])}' + \
        (f' · {_e(", ".join(conf["groups"]))}' if conf["groups"] else "") + "</span>"
    tags = "".join(f'<span class="chip tag" title="{_e(s["by"])} at {_e(s["at"])}">✓ {_e(s["tag"])}</span>'
                   for s in lab["signoffs"])
    m = core.get("method")
    stage = _e(core["stage"]) + (f' · {_e(m["name"])}' if m else "")
    title = f' title="{_e(m.get("detail", ""))}"' if m else ""
    return f'<span class="chip stage"{title}>{stage}</span>{level}{tags}'


def _source(s: dict) -> str:
    if s["kind"] == "generator":
        return f'generator {_e(s.get("tool", ""))} seed {_e(s.get("seed", "?"))}'
    loc = ", ".join(f"{k} {v}" for k, v in (s.get("locator") or {}).items())
    return f'{_e(s["kind"])} <code>{_e(s.get("id") or s.get("uri", ""))}</code>' + (f" ({_e(loc)})" if loc else "")


def _card(name: str, item: mneme.Item, sizes: dict) -> str:
    core, lab = item.record["core"], item.record["labels"]
    title = core.get("title") or item.description.get("title") or name
    srcs = "".join(f"<li>{_source(s)}</li>" for s in core["sources"]) or "<li>none</li>"
    links = "".join(f'<li>{_e(link["rel"])} <code>{_e(link["target"][13:29])}…</code></li>' for link in lab["links"])
    log = "".join(f'<li><code>{e["seq"]}</code> {_e(e["action"])} · {_e(e["by"])} · {_e(e["at"][:16].replace("T", " "))}</li>'
                  for e in item.record["log"])
    extra = []
    if lab.get("licence"):
        extra.append(f"licence {_e(lab['licence'])}")
    if lab.get("retention"):
        extra.append(f"keep until {_e(lab['retention'].get('until'))}")
    return (f'<article class="item"><header><h3><code>{_e(item.description["kind"])}</code> {_e(title)}</h3>'
            f'<div class="chips">{_chips(item)}</div></header>'
            f'<div class="body"><figure>{draw(item)}<figcaption>{item.n_rows} rows · '
            f'{", ".join(item.data)}</figcaption></figure><dl>'
            f'<dt>id</dt><dd><code title="{_e(item.id)}">{_e(item.id[:29])}…</code></dd>'
            f'<dt>producer</dt><dd>{_e(core["producer"]["tool"])} {_e(core["producer"].get("version", ""))}</dd>'
            f'<dt>sources</dt><dd><ul>{srcs}</ul></dd>'
            + (f'<dt>links</dt><dd><ul>{links}</ul></dd>' if links else "")
            + (f'<dt>labels</dt><dd>{" · ".join(extra)}</dd>' if extra else "")
            + f'<dt>log</dt><dd><ol class="log">{log}</ol></dd>'
            f'<dt>files</dt><dd><a href="examples/{name}.mneme.json">JSON</a> {sizes["json"]} · '
            f'<a href="examples/{name}.mneme.parquet">Parquet</a> {sizes["parquet"]}</dd></dl></div></article>')


def render(commit: str, run_url: str) -> str:
    exp = json.loads((EXAMPLES / "expected.json").read_text())
    cards = []
    for name in exp["items"]:
        item = mneme.read(EXAMPLES / f"{name}.mneme.json")
        sizes = {f: f"{(EXAMPLES / f'{name}.mneme.{f}').stat().st_size / 1024:.1f} KB" for f in ("json", "parquet")}
        cards.append(_card(name, item, sizes))
    built = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    short = commit[:7] if commit else "local"
    commit_link = f'<a href="{REPO}/commit/{_e(commit)}">{_e(short)}</a>' if commit else short
    run_link = f' · <a href="{_e(run_url)}">CI run</a>' if run_url else ""
    schemas = " · ".join(f'<a href="schemas/{n}-1.json">{n}</a>' for n in NAMES)
    return TEMPLATE.format(logo=_logo(), cards="".join(cards), n=len(cards), version=_e(mneme.__version__),
                           built=built, commit=commit_link, run=run_link, repo=REPO, schemas=schemas)


def _logo() -> str:
    def svg(theme):
        text = (ASSETS / f"mneme-logo-{theme}.svg").read_text()
        return text[text.index("<svg"):].replace("<svg ", '<svg role="img" aria-label="Mneme, Daedalus data and records" ', 1)
    return f'<div class="logo light">{svg("light")}</div><div class="logo dark">{svg("dark")}</div>'


def build(out: Path, commit: str = "", run_url: str = "") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ASSETS, out / "assets", dirs_exist_ok=True)
    (out / "examples").mkdir(exist_ok=True)
    for f in EXAMPLES.glob("*.mneme.*"):
        shutil.copy(f, out / "examples" / f.name)
    (out / "schemas").mkdir(exist_ok=True)
    for n in NAMES:
        (out / "schemas" / f"{n}-1.json").write_text(json.dumps(schema(n), indent=2) + "\n")
    (out / "index.html").write_text(render(commit, run_url))
    (out / ".nojekyll").write_text("")
    return out / "index.html"


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mneme · Daedalus data model</title>
<link rel="icon" href="assets/mneme-icon.svg" type="image/svg+xml">
<style>
:root {{ --ink:#282C30; --muted:#5F676F; --line:#D9DDE1; --accent:#F57816; --paper:#FFFFFF;
        --card:#F6F7F8; --mono:"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --ink:#F1F3F5; --muted:#AAB4BE; --line:#2A2F36; --accent:#FF891C; --paper:#101318; --card:#171B21; }}
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--paper); color:var(--ink);
       font:15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
a {{ color:inherit; text-decoration-color:var(--accent); text-underline-offset:2px; }}
code {{ font-family:var(--mono); font-size:.92em; }}
.top {{ border-bottom:1px solid var(--line); }}
.top .inner {{ max-width:1240px; margin:0 auto; padding:28px 24px 22px; display:flex; gap:28px; align-items:center; flex-wrap:wrap; }}
.logo svg {{ height:150px; width:auto; display:block; }}
.logo.dark {{ display:none; }}
@media (prefers-color-scheme: dark) {{ .logo.light {{ display:none; }} .logo.dark {{ display:block; }} }}
.top h1 {{ margin:0 0 6px; font-size:28px; font-weight:600; letter-spacing:.01em; }}
.top p {{ margin:0; color:var(--muted); max-width:680px; }}
.stats {{ display:flex; gap:22px; margin-top:14px; font-family:var(--mono); font-size:13px; color:var(--muted); flex-wrap:wrap; }}
.stats b {{ color:var(--ink); font-size:20px; display:block; font-weight:500; }}
.stats .rule {{ width:28px; height:2px; background:var(--accent); align-self:center; }}
main {{ max-width:1240px; margin:0 auto; padding:24px 24px 60px; }}
.cathead {{ display:flex; align-items:baseline; gap:14px; border-bottom:2px solid var(--ink); padding-bottom:6px; margin-top:28px; }}
.cathead h2 {{ margin:0; font-size:22px; }}
.catcount {{ font-family:var(--mono); font-size:13px; color:var(--muted); }}
.blurb {{ color:var(--muted); margin:10px 0 18px; max-width:860px; }}
.parts {{ display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:14px; }}
.part {{ background:var(--card); border:1px solid var(--line); border-radius:8px; padding:14px 16px; }}
.part h3 {{ margin:0 0 6px; font-size:16px; border-left:3px solid var(--accent); padding-left:8px; }}
.part p, .part ul {{ margin:0; font-size:14px; }}
.part ul {{ padding-left:18px; }}
.item {{ background:var(--card); border:1px solid var(--line); border-radius:8px; padding:16px 18px; margin-bottom:16px; }}
.item header {{ display:flex; align-items:center; gap:12px; flex-wrap:wrap; }}
.item h3 {{ margin:0; font-size:17px; }}
.item h3 code {{ border-left:3px solid var(--accent); padding-left:8px; font-size:16px; margin-right:6px; }}
.chips {{ margin-left:auto; display:flex; gap:6px; flex-wrap:wrap; }}
.chip {{ font-family:var(--mono); font-size:11px; border:1px solid var(--ink); border-radius:99px; padding:1px 8px; }}
.chip.stage {{ background:var(--ink); color:var(--paper); }}
.chip.lvl-open {{ border-style:dashed; }}
.chip.lvl-restricted {{ border-color:var(--accent); color:var(--accent); }}
.chip.tag {{ border-color:var(--muted); color:var(--muted); }}
.body {{ display:grid; grid-template-columns:320px 1fr; gap:20px; margin-top:12px; }}
@media (max-width:820px) {{ .body, .parts {{ grid-template-columns:1fr; }} }}
figure {{ margin:0; }}
svg.plot {{ width:100%; height:auto; background:var(--paper); border:1px solid var(--line); border-radius:4px; }}
svg.plot .frame {{ fill:none; stroke:var(--line); }}
svg.plot .ax, svg.plot .lab {{ font:9px var(--mono); fill:var(--muted); text-anchor:middle; }}
svg.plot .lab {{ text-anchor:start; }}
figcaption {{ font-family:var(--mono); font-size:11px; color:var(--muted); margin-top:4px; }}
dl {{ display:grid; grid-template-columns:90px 1fr; gap:4px 12px; margin:0; font-size:13px; }}
dt {{ font-family:var(--mono); color:var(--muted); font-size:12px; }}
dd {{ margin:0; }}
dd ul, dd ol {{ margin:0; padding-left:18px; }}
.log {{ list-style:none; padding-left:0 !important; }}
.log li {{ font-family:var(--mono); font-size:12px; }}
footer {{ border-top:1px solid var(--line); color:var(--muted); font-size:12px; font-family:var(--mono); }}
footer .inner {{ max-width:1240px; margin:0 auto; padding:16px 24px; }}
</style>
</head>
<body>
<div class="top"><div class="inner">
  {logo}
  <div>
    <h1>The Daedalus data model</h1>
    <p>Mneme stores every plot that Daedalus generates, reads or extracts as one file: the numbers,
       what they show, and a record of where they came from, who signed them off and who may see
       them. The record travels inside the file, and a searchable catalogue keeps its newest
       copy under the item's content hash.</p>
    <div class="stats"><div><b>{n}</b>example items</div><div><b>3</b>stages</div><div><b>3</b>levels</div>
      <span class="rule"></span>
      <div><a href="{repo}">niaux-dev/mneme</a> {version}<br><a href="{repo}/blob/main/docs/format.md">format</a> · schemas: {schemas}</div></div>
  </div>
</div></div>
<main>
<div class="cathead"><h2>One item, three parts</h2></div>
<div class="parts" style="margin-top:14px">
  <div class="part"><h3>Data</h3><p>One long table, one row per point, bin, cell or wedge:
    <code>series</code>, <code>x</code>, <code>y</code>, bin edges, errors, <code>z</code>, <code>label</code>.
    Parquet (zstd) for large items, JSON for small ones.</p></div>
  <div class="part"><h3>Description</h3><p>What was drawn: panels and axes (quantity, unit, scale,
    limits) and series with their mark (line, markers, hist, band, bar, cells, contour, wedge).</p></div>
  <div class="part"><h3>Record</h3><ul><li>stage: generated, read or extracted</li>
    <li>method: how the numbers were obtained (extracted: direct or estimated)</li>
    <li>producer, sources, links to other items</li><li>sign-off tags, confidentiality and access groups</li>
    <li>an append-only, hash-chained log of every change</li></ul></div>
</div>
<div class="cathead"><h2>Examples</h2><span class="catcount">{n} items</span></div>
<p class="blurb">The shared test items every Mneme implementation (Python and Rust) must read with
the same ids and hashes. Each plot below is redrawn from its data table alone.</p>
{cards}
</main>
<footer><div class="inner">DAEDALUS · MNEME — built {built} from {commit}{run}</div></footer>
</body>
</html>
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("_site"))
    ap.add_argument("--commit", default="")
    ap.add_argument("--run-url", default="")
    args = ap.parse_args(argv)
    print(build(args.out, args.commit, args.run_url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
