# Mneme format, version 1

This is the reference for `mneme/file/1`, `mneme/plot/1`, `mneme/record/1` and the catalogue.
The Python package (`src/mneme`) and the Rust crate (`crates/mneme`) implement it; both must
reproduce the ids and hashes in [`tests/conformance/expected.json`](../tests/conformance/expected.json).
JSON Schemas: [record](../src/mneme/schemas/record-1.json), [plot](../src/mneme/schemas/plot-1.json),
[file](../src/mneme/schemas/file-1.json) (also `mneme schema <name>`).

## Items

An **item** is the unit Mneme stores: one plot (more types later, see [Next](#next)). It has three parts:

| Part | What | Changes? |
|---|---|---|
| data | one long table with the plotted numbers | never |
| description | what was drawn: panels, axes, series and their marks | never |
| record | where it came from, its stage, sign-offs, confidentiality, and the log of changes | append only |

The item **id** is a content hash over description and data:
`mneme:sha256:<hex>`. It does not cover the record, so a sign-off or a change of confidentiality
keeps the id, and the same numbers always get the same id, whoever made them.

## Never alone: where the record lives

The record is never a separate file next to the data (a "sidecar"), because sidecars get left
behind when a file is copied, mailed or uploaded. Instead it lives in two places:

1. **Inside the item file.** Parquet: the footer's key-value metadata (`mneme.format`,
   `mneme.record`, `mneme.description`), which every Parquet and Arrow reader keeps with the
   table. JSON: the `record` member next to `data`. Mneme refuses to read a file without it
   ("the data has been separated from its record"); you cannot get the numbers through Mneme
   without the record.
2. **In the catalogue**, keyed by the id. The catalogue holds the newest record: sign-offs given
   after a file was copied are not lost, and `Catalogue.open(path)` returns the file's data with
   the catalogue's record when that one is newer.

If the embedded record is stripped anyway (for example by a tool that rewrites the Parquet file),
`Catalogue.reattach(table)` finds the item again by the hash of the data alone and puts record and
description back.

The trade-off: the embedded copy can be stale (it is a snapshot from when the file was written),
and changing it means rewriting the file. For Parquet that is a full rewrite, cheap at plot sizes.
The catalogue is therefore the authority for *current* sign-off and confidentiality; the file
is the authority for *content* and carries enough of the record to be self-describing and to be
re-indexed into an empty catalogue.

## Data table

One row per point, bin, cell or wedge. Columns, in this canonical order; `series` is required,
the others are present only if some row uses them (writers drop all-null columns):

| Column | Type | Meaning |
|---|---|---|
| `series` | int64 | index into `description.series` |
| `label` | utf8 | category (bar), wedge name (pie) |
| `x`, `y` | float64 | point position |
| `x_lo`, `x_hi` | float64 | bin extent along x |
| `y_lo`, `y_hi` | float64 | extent along y: 2D bin edges, or band edges |
| `z` | float64 | cell or grid value (hist2d, matrix, contour) |
| `ex_lo`, `ex_hi`, `ey_lo`, `ey_hi` | float64 | error bar lengths below/above (>= 0) |

Nulls mean "not applicable". NaN and infinities are not allowed (they have no canonical form and
JSON cannot hold them); a missing value is a null.

## Description (`mneme/plot/1`)

```json
{"schema": "mneme/plot/1", "kind": "hist1d", "title": "...", "caption": "...",
 "panels": [{"x": {"label": "Q [ke]", "quantity": "deposited charge", "symbol": "Q", "unit": "ke",
                   "scale": "linear", "lim": [0, 60]},
             "y": {"label": "Entries / 2.4 ke", "scale": "linear"},
             "y2": null, "label": "(a)"}],
 "series": [{"name": "single muons", "mark": "hist", "panel": 0, "y_axis": "y", "style": {}}],
 "extra": {}}
```

`kind` is free text (the producer's plot kind). `scale` is `linear`, `log` or `category`
(`categories` lists the tick labels). Each series has a **mark**, which fixes the columns its
rows must fill:

| Mark | Required columns |
|---|---|
| `line`, `step`, `markers` | `x`, `y` (markers may add `ex_*`, `ey_*`) |
| `hist` | `x_lo`, `x_hi`, `y` |
| `band` | `x`, `y_lo`, `y_hi` |
| `bar` | `y`, and `label` or `x` |
| `cells` | `x_lo`, `x_hi`, `y_lo`, `y_hi`, `z` |
| `contour` | `x`, `y`, `z` |
| `wedge` | `label`, `y` |

Multi-panel figures have several panels; a twin-axis plot has `y2` and series with
`"y_axis": "y2"`. `style` holds optional drawing hints (colour, line style) that an extractor may
use to match a legend; `extra` holds anything else the producer wants hashed with the content.
Unset optional fields are left out, so a description has one spelling (writers normalise it,
readers reject a description that is not in normal form).

## Record (`mneme/record/1`)

```json
{"schema": "mneme/record/1",
 "id": "mneme:sha256:…",
 "core": {"type": "plot", "content_schema": "mneme/plot/1", "stage": "extracted",
          "created": "2026-12-07T09:00:00Z", "title": "…",
          "method": {"name": "direct", "detail": "vector PDF, axes calibrated from tick labels"},
          "producer": {"tool": "lynceus", "version": "0.1.0", "run": "…", "agent": "…", "operator": "…"},
          "sources": [{"kind": "document", "id": "ITK-TB-2026-004", "uri": "…", "hash": "sha256:…",
                       "locator": {"page": 12, "figure": "7"}}]},
 "labels": {"confidentiality": {"level": "internal", "groups": ["itk-pixel"]},
            "signoffs": [{"tag": "approved", "by": "b.approver", "at": "…", "seq": 3, "role": "…", "note": "…"}],
            "links": [{"rel": "compared_with", "target": "mneme:sha256:…"}],
            "licence": "CC-BY-4.0", "retention": {"until": "2031-12-31", "policy": "TDR archive"}},
 "log": [{"seq": 0, "at": "…", "by": "lynceus", "action": "create", "data": {…labels…},
          "prev": "sha256:<anchor>", "hash": "sha256:…"}, …]}
```

**core** is fixed when the item is made:

* `stage`: `generated` (numbers made by a generator, known truth), `read` (numbers taken as
  published in machine-readable form, e.g. a HEPData table or the document's own data),
  `extracted` (numbers recovered from a figure by an extractor or a person).
* `method`: how the numbers were obtained, `{"name": …, "detail": …}` with free-text `detail`.
  The names are a vocabulary per stage that grows over time (adding one is a minor change: one
  entry in `METHODS` in Python and Rust and a row here; `mneme methods` lists them). Extracted
  items must name one; the other stages have none yet and carry no method.

  | Stage | Method | Meaning |
  |---|---|---|
  | extracted | `direct` | computed from the figure's own drawing (vector coordinates through the axis calibration); exact up to drawing precision |
  | extracted | `estimated` | estimated from how the figure looks (raster digitising, reading by eye, a model's estimate); approximate |

  The method is part of the core, so it is covered by the record chain, and the catalogue can
  filter on it (`search(method="direct")`). It is not part of the content hash: the same numbers
  have the same id however they were obtained.
* `producer`: the tool and version; optionally the run, the agent (model) and the operator.
* `sources`: where it came from. `kind` is `document` (id, uri, hash of the document, locator
  such as page and figure), `item` (another Mneme item, by id), `generator` (tool, version, seed),
  `dataset` or `other`.

**labels** may change, but only through the log:

* `confidentiality.level`: `open`, `internal` or `restricted`; `groups` are the access groups,
  required unless open, empty if open (sorted, unique).
* `signoffs`: any number of tags, each by one person (a person signs a tag once).
* `links`: relations to other items added after creation: `derived_from`, `extracted_from`,
  `truth_of`, `same_as`, `supersedes`, `compared_with`, `rendered_as`, `cites`.
* `licence` (SPDX id or a short name) and `retention` (`until`, `policy`), optional.

**log** is append-only. Actions: `create` (entry 0 only; `data` holds the initial labels),
`signoff` (`tag`, `role`, `note`), `revoke` (`tag`, `signer`), `classify` (`level`, `groups`),
`link` / `unlink` (`rel`, `target`), `set` (`licence`, `retention`). Each entry's `hash` is the
hash of the entry without `hash`; its `prev` is the hash of the entry before, and entry 0's
`prev` is the **anchor**, the hash of `{"id": …, "core": …}`. Verification replays the log from
empty labels and checks every link of the chain and that the result equals `labels`. So editing
core, labels or any past entry breaks verification, and two copies of a record can be compared
by their **head** (last entry hash): one record is newer than another if its log starts with the
other's whole log.

This is tamper-*evidence* against careless or casual edits, not against someone who rewrites the
whole chain: there are no signatures yet (see [Next](#next)). The catalogue's head is the
reference: a file whose history does not extend the catalogue's is refused as a conflict.

## Hashes

* JSON is hashed in its RFC 8785 canonical form (JCS: keys sorted by UTF-16 code units, no
  whitespace, ECMAScript number formatting, so `1.0` and `1` hash the same). `json_hash(x) =
  "sha256:" + hex(sha256(JCS(x)))`.
* The data table is hashed column by column, independent of Parquet or JSON encoding:
  `u64 ncols`, then per column `u64 len(name)`, `name`, a type tag (`f` float64, `i` int64,
  `s` utf8, `b` bool), `u64 nrows`, one validity byte per row (0 null, 1 value), then the values:
  little-endian f64/i64 (0 for nulls), one byte per bool, or `u64 len` + UTF-8 bytes per string.
  All integers little-endian.
* `id = "mneme:sha256:" + hex(sha256("mneme/content/1\0" + JCS(description) + "\0" + table))`.
* The catalogue's data hash (for `reattach`) is `"sha256:" + hex(sha256(table))`.

## JSON or Parquet

Both forms hold the same item and give the same id; `mneme convert` switches between them.
`mneme.save()` writes JSON up to 1000 table cells (rows x columns), Parquet (zstd) above.
Measured with `python tools/sizes.py` (line plots, 2 series):

| points | JSON (full precision) | Parquet | JSON (4 digits) | Parquet (4 digits) |
|---:|---:|---:|---:|---:|
| 20 | 2.0 KB | 1.7 KB | 1.7 KB | 1.7 KB |
| 200 | 7.0 KB | 3.7 KB | 4.5 KB | 3.2 KB |
| 1 000 | 29.9 KB | 12.8 KB | 17.7 KB | 8.5 KB |
| 10 000 | 296 KB | 112 KB | 174 KB | 50 KB |
| 100 000 | 3.0 MB | 1.2 MB | 1.8 MB | 0.5 MB |

Below about 300 points the record (about 1.5 KB) dominates and both forms are the same size;
JSON then wins on everything else: it can be read and diffed by people and agents, reviewed in a
pull request, embedded in a web page, and read without Arrow (about 0.2 ms against 1 to 3 ms for
Parquet in Python). Above a few thousand cells Parquet is 2.5 to 3.5 times smaller and reads
faster, and it is what analysis tools (pandas, polars, DuckDB, Arrow in Rust) read directly.
Most plots in papers are small, so most items will be JSON.

## Catalogue

One SQLite file (`mneme catalogue …`, `mneme.Catalogue`), catalogue schema version 2 (an older
file is refused; re-index it). Tables: `items` (one row per id with type, kind, stage, method, level, producer, title, data hash, head and the full record and description),
`locations` (every known copy of an item file), `access_groups`, `signoffs`, `sources`, `links`,
and an FTS5 full-text index over titles, axis labels and quantities, series names, sources and
tags. Rules:

* `add` verifies the item. A record replaces the stored one only if its log extends it;
  a different history for the same id is a conflict (also when the same numbers are made twice
  with different records).
* `amend` appends a log entry to the catalogue's record (the system of record for sign-off).
* `search(text, kind, stage, method, level, signoffs, producer, source, linked_to, viewer_groups)`.
  Internal and restricted items are visible only to viewers in one of their groups.
* Confidentiality inheritance: an item made from a catalogued item (source `item`, or link
  `derived_from` / `extracted_from`) may not be less confidential than it, nor open it to new
  groups at the same level. `strict=False` overrides this for an explicit declassification.

## Next

Not in version 1, proposed for later versions:

* **Signatures** on log entries (SSH or Sigstore keys, or the CERN CA), so that the chain proves
  who signed off, not only that nothing changed since. Today `by` is a name the writer supplies.
* **Tables** (`mneme/table/1`) and **blobs** (a figure PDF or PNG with its record, e.g. in XMP or
  a PNG text chunk, or a Mneme envelope), so the figure a plot was read from is an item too.
* **Extraction uncertainty** columns (`x_unc`, `y_unc`) for extracted values.
* An **embargo** date next to the confidentiality level, and retention enforcement.
* A catalogue **server** (the same tables behind an API), with groups taken from the CERN
  e-groups instead of from the caller.
