<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/assets/mneme-logo-dark.svg">
  <img alt="Mneme, Daedalus data and records" src="site/assets/mneme-logo-light.svg" height="160">
</picture>

# Mneme

[![ci](https://github.com/niaux-dev/mneme/actions/workflows/ci.yml/badge.svg)](https://github.com/niaux-dev/mneme/actions/workflows/ci.yml)
[![site](https://img.shields.io/badge/site-niaux--dev.github.io%2Fmneme-F57816)](https://niaux-dev.github.io/mneme/)

Mneme was the Muse of memory, one of the three original Muses, before there were nine.
Here she keeps what Daedalus makes and reads, and remembers where each piece came from.

Mneme is the common data model of Daedalus. Every plot that a Daedalus component generates,
reads from a publication or extracts from a figure is stored as one **item**: the numbers, a
description of what was drawn, and a **record** of where it came from, what stage it is in,
who signed it off and who may see it. A **catalogue** makes items searchable.

The full specification is [docs/format.md](docs/format.md).

## The model in short

* **Data**: one long table, one row per point, bin, cell or wedge (`series`, `x`, `y`, bin edges,
  errors, `z`, `label`). Parquet (zstd) for large items, JSON for small ones; both hold the same
  item and give the same id.
* **Description** (`mneme/plot/1`): panels, axes (quantity, unit, scale, limits) and series with
  their mark (`line`, `step`, `markers`, `hist`, `band`, `bar`, `cells`, `contour`, `wedge`).
* **Record** (`mneme/record/1`):
  * stage: `generated`, `read` or `extracted`, and for extracted items the method
    (`direct` from the drawing, `estimated` from the look; a vocabulary that grows, `mneme methods`)
  * producer (tool, version, run, agent, operator) and sources (documents with page and figure,
    generator runs, datasets, other items), plus links to other items
  * sign-off tags (any number, each with who and when), confidentiality level (`open`,
    `internal`, `restricted`) and access groups, licence, retention
  * an append-only log of every change, each entry chained to the one before by its hash, so
    edits to the record show up
* **Id**: `mneme:sha256:…`, a hash of description and data. A sign-off does not change it; the
  same numbers always get the same id.

**Never alone.** The record is not a sidecar file. It is embedded in the item file (Parquet
footer metadata, or the `record` member of a JSON item), and the catalogue keeps the newest copy
under the item id. Mneme refuses data without a record, a catalogue can re-attach a record to
data that lost it, and a stale embedded record is replaced by the catalogue's newer one.

## Layout

| Path | What |
|---|---|
| `src/mneme` | Python package: model, files, record, catalogue, `mneme` CLI |
| `src/mneme/schemas` | JSON Schemas for record, plot description and JSON item file |
| `crates/mneme` | Rust crate: reads, verifies and writes the same files |
| `tests/conformance` | example items with their expected ids and hashes, shared by both |
| `docs/format.md` | the format specification |
| `tools/` | example generator, size measurements, the GitHub Pages site |

## Quick start

Needs Python 3.10+ (and Rust 1.88+ for the crate).

```bash
pip install -e ".[dev]"
pytest                                                     # Python tests
cargo test                                                 # Rust tests on the same examples
mneme verify tests/conformance                             # content hash, plot rules, record chain
mneme info tests/conformance/markers_extracted.mneme.json
mneme signoff some.mneme.json approved --by a.person --role convener
mneme classify some.mneme.json restricted --group itk-pixel --by a.person
mneme convert some.mneme.json some.mneme.parquet           # same id
mneme catalogue add cat.sqlite tests/conformance
mneme catalogue search cat.sqlite "charge" --signoff truth-checked
mneme catalogue search cat.sqlite --stage extracted --method direct --group itk-pixel
mneme schema record                                        # JSON Schema
python tools/build_site.py --out _site/                    # the site, locally
```

```python
import mneme
from mneme import Axis, Panel, PlotDescription, Series

desc = PlotDescription(kind="hist1d",
                       panels=[Panel(x=Axis("Q [ke]", "deposited charge", "Q", "ke"), y=Axis("Entries"))],
                       series=[Series("single muons", "hist")])
item = mneme.plot_item(desc, {"series": [0, 0], "x_lo": [0, 2.4], "x_hi": [2.4, 4.8], "y": [219, 204]},
                       stage="extracted", method="direct", producer={"tool": "lynceus", "version": "0.1.0"},
                       sources=[{"kind": "document", "id": "arXiv:2601.00001", "locator": {"page": 4, "figure": "3"}}],
                       confidentiality={"level": "internal", "groups": ["itk-pixel"]})
item = item.signoff("extraction-reviewed", by="a.person")
path = mneme.save(item, "out/")                     # JSON or Parquet by size; record inside

cat = mneme.Catalogue("cat.sqlite")
cat.add(path)
cat.search("charge", stage="extracted", viewer_groups=["itk-pixel"])
```

```rust
let item = mneme::read("out/hist.mneme.parquet")?;   // verifies hash and record
println!("{} {}", item.id(), item.record["core"]["stage"]);
```

## Testing

`tests/conformance` holds eight example items that cover every mark, stage and confidentiality
level, as JSON and as Parquet, with their expected ids and log hashes in `expected.json`
(regenerate with `python tools/make_examples.py`; a test fails if they are stale). The Python
and Rust tests both read them and must reproduce every id and hash, and CI also has Rust rewrite
every example for Python to verify. The [site](https://niaux-dev.github.io/mneme/) shows the
examples, each plot redrawn from its data table alone, next to its record.

## Licence

MIT OR Apache-2.0, like the other Daedalus components.
