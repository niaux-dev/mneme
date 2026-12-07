//! The plot model, schema `mneme/plot/1` (see `src/mneme/plot.py`).

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::Error;
use crate::table::{ColumnData, Table};

pub const PLOT_SCHEMA: &str = "mneme/plot/1";

/// Data columns in canonical order, with their types.
pub const COLUMNS: &[(&str, &str)] = &[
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
];

/// Marks and the columns their rows must fill.
pub const MARKS: &[(&str, &[&str])] = &[
    ("line", &["x", "y"]),
    ("step", &["x", "y"]),
    ("markers", &["x", "y"]),
    ("hist", &["x_lo", "x_hi", "y"]),
    ("band", &["x", "y_lo", "y_hi"]),
    ("bar", &["y"]),
    ("cells", &["x_lo", "x_hi", "y_lo", "y_hi", "z"]),
    ("contour", &["x", "y", "z"]),
    ("wedge", &["label", "y"]),
];

pub fn column_type(name: &str) -> Option<&'static str> {
    COLUMNS.iter().find(|(c, _)| *c == name).map(|(_, t)| *t)
}

fn linear() -> String {
    "linear".into()
}

fn is_y(s: &str) -> bool {
    s == "y"
}

fn y() -> String {
    "y".into()
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Axis {
    #[serde(default)]
    pub label: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub symbol: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unit: Option<String>,
    #[serde(default = "linear")]
    pub scale: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub lim: Option<[f64; 2]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub categories: Option<Vec<String>>,
}

impl Default for Axis {
    fn default() -> Self {
        Axis {
            label: String::new(),
            quantity: None,
            symbol: None,
            unit: None,
            scale: linear(),
            lim: None,
            categories: None,
        }
    }
}

impl Axis {
    pub fn new(label: &str) -> Self {
        Axis {
            label: label.into(),
            ..Default::default()
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(deny_unknown_fields)]
pub struct Panel {
    #[serde(default)]
    pub x: Axis,
    #[serde(default)]
    pub y: Axis,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub y2: Option<Axis>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Series {
    pub name: String,
    pub mark: String,
    #[serde(default)]
    pub panel: usize,
    #[serde(default = "y")]
    pub y_axis: String,
    #[serde(default)]
    pub style: serde_json::Map<String, Value>,
}

impl Series {
    pub fn new(name: &str, mark: &str) -> Self {
        Series {
            name: name.into(),
            mark: mark.into(),
            panel: 0,
            y_axis: y(),
            style: Default::default(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct PlotDescription {
    pub schema: String,
    pub kind: String,
    pub panels: Vec<Panel>,
    #[serde(default)]
    pub series: Vec<Series>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub caption: Option<String>,
    #[serde(default)]
    pub extra: serde_json::Map<String, Value>,
}

impl PlotDescription {
    pub fn new(kind: &str, panels: Vec<Panel>, series: Vec<Series>) -> Self {
        PlotDescription {
            schema: PLOT_SCHEMA.into(),
            kind: kind.into(),
            panels,
            series,
            title: None,
            caption: None,
            extra: Default::default(),
        }
    }

    pub fn to_value(&self) -> Value {
        serde_json::to_value(self).expect("description serialises")
    }

    pub fn from_value(v: &Value) -> Result<Self, Error> {
        if v.get("schema").and_then(Value::as_str) != Some(PLOT_SCHEMA) {
            return Err(Error::Plot(format!("not a {PLOT_SCHEMA} description")));
        }
        serde_json::from_value(v.clone()).map_err(|e| Error::Plot(e.to_string()))
    }
}

fn err<T>(msg: String) -> Result<T, Error> {
    Err(Error::Plot(msg))
}

/// Check a description and its data table against the plot rules (as `mneme.plot.validate`).
pub fn validate(d: &PlotDescription, data: &Table) -> Result<(), Error> {
    if d.panels.is_empty() {
        return err("a plot needs at least one panel".into());
    }
    for p in &d.panels {
        for a in [Some(&p.x), Some(&p.y), p.y2.as_ref()]
            .into_iter()
            .flatten()
        {
            if !["linear", "log", "category"].contains(&a.scale.as_str()) {
                return err(format!("axis scale {:?} not allowed", a.scale));
            }
        }
    }
    for (i, s) in d.series.iter().enumerate() {
        if !MARKS.iter().any(|(m, _)| *m == s.mark) {
            return err(format!(
                "series {i} ({:?}): mark {:?} unknown",
                s.name, s.mark
            ));
        }
        if s.panel >= d.panels.len() {
            return err(format!(
                "series {i} ({:?}): panel {} does not exist",
                s.name, s.panel
            ));
        }
        if !is_y(&s.y_axis) && s.y_axis != "y2" {
            return err(format!("series {i}: y_axis must be 'y' or 'y2'"));
        }
        if s.y_axis == "y2" && d.panels[s.panel].y2.is_none() {
            return err(format!(
                "series {i} ({:?}) uses y2 but panel {} has none",
                s.name, s.panel
            ));
        }
    }
    // columns: known, typed, canonical order, equal length
    let mut last = None;
    for c in &data.columns {
        let pos = COLUMNS.iter().position(|(n, _)| *n == c.name);
        let Some(pos) = pos else {
            return err(format!("unknown data column {:?}", c.name));
        };
        if last.is_some_and(|l| pos <= l) {
            return err("data columns are not in canonical order".into());
        }
        last = Some(pos);
        let ok = matches!(
            (COLUMNS[pos].1, &c.data),
            ("float64", ColumnData::Float64(_))
                | ("int64", ColumnData::Int64(_))
                | ("utf8", ColumnData::Utf8(_))
        );
        if !ok {
            return err(format!("column {:?} has the wrong type", c.name));
        }
        if c.data.len() != data.n_rows() {
            return err(format!(
                "column {:?} has {} rows, expected {}",
                c.name,
                c.data.len(),
                data.n_rows()
            ));
        }
    }
    let Some(ColumnData::Int64(series)) = data.get("series") else {
        return err("data needs a 'series' column".into());
    };
    if data.columns[0].name != "series" {
        return err("'series' must be the first column".into());
    }
    for name in ["ex_lo", "ex_hi", "ey_lo", "ey_hi"] {
        if let Some(ColumnData::Float64(v)) = data.get(name)
            && v.iter().flatten().any(|x| *x < 0.0)
        {
            return err(format!("{name} is an error magnitude and must be >= 0"));
        }
    }
    let present = |col: &str, r: usize| data.get(col).is_some_and(|c| !c.is_null(r));
    for (r, si) in series.iter().enumerate() {
        let Some(si) = si.filter(|s| *s >= 0 && (*s as usize) < d.series.len()) else {
            return err(format!(
                "row {r}: series is not an index into {} series",
                d.series.len()
            ));
        };
        let mark = d.series[si as usize].mark.as_str();
        let need = MARKS
            .iter()
            .find(|(m, _)| *m == mark)
            .map(|(_, n)| *n)
            .unwrap_or(&[]);
        if mark == "bar" && !present("label", r) && !present("x", r) {
            return err(format!("row {r}: bar rows need a label or an x"));
        }
        for c in need {
            if !present(c, r) {
                return err(format!(
                    "row {r}: series {si} is drawn as {mark:?} and needs column {c:?}"
                ));
            }
        }
    }
    // optional columns that are all null are dropped by writers
    for c in data.columns.iter().skip(1) {
        if (0..c.data.len()).all(|i| c.data.is_null(i)) {
            return err(format!("column {:?} is all null (leave it out)", c.name));
        }
    }
    Ok(())
}
