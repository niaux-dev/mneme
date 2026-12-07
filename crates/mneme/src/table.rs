//! The data table of an item and its canonical bytes.

use crate::Error;

/// Values of one column; `None` is a null.
#[derive(Debug, Clone, PartialEq)]
pub enum ColumnData {
    Float64(Vec<Option<f64>>),
    Int64(Vec<Option<i64>>),
    Utf8(Vec<Option<String>>),
    Bool(Vec<Option<bool>>),
}

impl ColumnData {
    pub fn len(&self) -> usize {
        match self {
            ColumnData::Float64(v) => v.len(),
            ColumnData::Int64(v) => v.len(),
            ColumnData::Utf8(v) => v.len(),
            ColumnData::Bool(v) => v.len(),
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    pub fn is_null(&self, i: usize) -> bool {
        match self {
            ColumnData::Float64(v) => v[i].is_none(),
            ColumnData::Int64(v) => v[i].is_none(),
            ColumnData::Utf8(v) => v[i].is_none(),
            ColumnData::Bool(v) => v[i].is_none(),
        }
    }

    fn tag(&self) -> u8 {
        match self {
            ColumnData::Float64(_) => b'f',
            ColumnData::Int64(_) => b'i',
            ColumnData::Utf8(_) => b's',
            ColumnData::Bool(_) => b'b',
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Column {
    pub name: String,
    pub data: ColumnData,
}

/// Columns in canonical order (see `plot::COLUMNS`).
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Table {
    pub columns: Vec<Column>,
}

impl Table {
    pub fn get(&self, name: &str) -> Option<&ColumnData> {
        self.columns
            .iter()
            .find(|c| c.name == name)
            .map(|c| &c.data)
    }

    pub fn n_rows(&self) -> usize {
        self.columns.first().map_or(0, |c| c.data.len())
    }

    /// Canonical bytes, as in `mneme.canon.table_bytes`.
    pub fn canonical_bytes(&self) -> Result<Vec<u8>, Error> {
        let mut out = Vec::new();
        out.extend((self.columns.len() as u64).to_le_bytes());
        for c in &self.columns {
            let name = c.name.as_bytes();
            out.extend((name.len() as u64).to_le_bytes());
            out.extend(name);
            out.push(c.data.tag());
            let n = c.data.len();
            out.extend((n as u64).to_le_bytes());
            out.extend((0..n).map(|i| u8::from(!c.data.is_null(i))));
            match &c.data {
                ColumnData::Float64(v) => {
                    for x in v {
                        let x = x.unwrap_or(0.0);
                        if !x.is_finite() {
                            return Err(Error::Canon(format!(
                                "column {:?}: non-finite value {x}",
                                c.name
                            )));
                        }
                        out.extend(x.to_le_bytes());
                    }
                }
                ColumnData::Int64(v) => v
                    .iter()
                    .for_each(|x| out.extend(x.unwrap_or(0).to_le_bytes())),
                ColumnData::Bool(v) => out.extend(v.iter().map(|x| u8::from(x.unwrap_or(false)))),
                ColumnData::Utf8(v) => {
                    for x in v {
                        let b = x.as_deref().unwrap_or("").as_bytes();
                        out.extend((b.len() as u64).to_le_bytes());
                        out.extend(b);
                    }
                }
            }
        }
        Ok(out)
    }
}
