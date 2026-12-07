//! Items and their files (JSON and Parquet), as `src/mneme/item.py`.

use std::fs::File;
use std::path::Path;
use std::sync::Arc;

use arrow_array::{
    Array, ArrayRef, BooleanArray, Float64Array, Int64Array, RecordBatch, StringArray,
};
use arrow_schema::{DataType, Field, Schema};
use parquet::arrow::ArrowWriter;
use parquet::arrow::arrow_reader::{ArrowReaderOptions, ParquetRecordBatchReaderBuilder};
use parquet::arrow::arrow_writer::ArrowWriterOptions;
use parquet::basic::{Compression, ZstdLevel};
use parquet::file::metadata::KeyValue;
use parquet::file::properties::{EnabledStatistics, WriterProperties};
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};

use crate::Error;
use crate::canon::{CONTENT_DOMAIN, canonical_json, sha256_hex};
use crate::plot::{PLOT_SCHEMA, PlotDescription, column_type, validate};
use crate::record::{self, Origin};
use crate::table::{Column, ColumnData, Table};

pub const FILE_FORMAT: &str = "mneme/file/1";
pub const META_FORMAT: &str = "mneme.format";
pub const META_RECORD: &str = "mneme.record";
pub const META_DESCRIPTION: &str = "mneme.description";
pub const JSON_SUFFIX: &str = ".mneme.json";
pub const PARQUET_SUFFIX: &str = ".mneme.parquet";

/// `mneme:sha256:<hex>` over description and data.
pub fn content_id(description: &Value, data: &Table) -> Result<String, Error> {
    let mut h = Sha256::new();
    h.update(CONTENT_DOMAIN);
    h.update(canonical_json(description)?);
    h.update([0u8]);
    h.update(data.canonical_bytes()?);
    Ok(format!(
        "mneme:sha256:{}",
        h.finalize()
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>()
    ))
}

#[derive(Debug, Clone, PartialEq)]
pub struct Item {
    pub record: Value,
    pub description: Value,
    pub data: Table,
}

impl Item {
    pub fn id(&self) -> &str {
        self.record["id"].as_str().unwrap_or("")
    }

    pub fn data_hash(&self) -> Result<String, Error> {
        Ok(format!(
            "sha256:{}",
            sha256_hex(&self.data.canonical_bytes()?)
        ))
    }

    /// Content matches the id, the plot follows the rules, and the record verifies.
    pub fn verify(&self) -> Result<(), Error> {
        let d = PlotDescription::from_value(&self.description)?;
        if canonical_json(&d.to_value())? != canonical_json(&self.description)? {
            return Err(Error::Item("description is not in normal form".into()));
        }
        validate(&d, &self.data)?;
        let cid = content_id(&self.description, &self.data)?;
        if cid != self.id() {
            return Err(Error::Item(format!(
                "content hash {cid} does not match record id {}",
                self.id()
            )));
        }
        if self.record["core"]["content_schema"].as_str() != Some(PLOT_SCHEMA) {
            return Err(Error::Item(
                "record core.content_schema does not match the description".into(),
            ));
        }
        record::verify(&self.record)
    }

    /// Add a log entry (signoff, classify, link, ...) and return the changed item.
    pub fn amend(&self, action: &str, data: Value, by: &str, at: &str) -> Result<Item, Error> {
        Ok(Item {
            record: record::amend(&self.record, action, data, by, at)?,
            ..self.clone()
        })
    }
}

/// Make a new plot item: validate, hash, and attach a fresh record.
pub fn plot_item(
    description: &PlotDescription,
    data: Table,
    origin: &Origin,
) -> Result<Item, Error> {
    let desc = description.to_value();
    validate(description, &data)?;
    let id = content_id(&desc, &data)?;
    let mut o = origin.clone();
    if o.title.is_none() {
        o.title = description.title.clone();
    }
    let record = record::new_record(&id, PLOT_SCHEMA, &o)?;
    Ok(Item {
        record,
        description: desc,
        data,
    })
}

// ------------------------------------------------------------------ JSON

fn value_column(name: &str, v: &Value) -> Result<Column, Error> {
    let a = v
        .as_array()
        .ok_or_else(|| Error::Item(format!("data column {name:?} is not an array")))?;
    let bad = || {
        Error::Item(format!(
            "data column {name:?} has a value of the wrong type"
        ))
    };
    let data = match column_type(name) {
        Some("float64") => ColumnData::Float64(
            a.iter()
                .map(|x| {
                    if x.is_null() {
                        Ok(None)
                    } else {
                        x.as_f64().map(Some).ok_or_else(bad)
                    }
                })
                .collect::<Result<_, _>>()?,
        ),
        Some("int64") => ColumnData::Int64(
            a.iter()
                .map(|x| {
                    if x.is_null() {
                        Ok(None)
                    } else {
                        x.as_i64().map(Some).ok_or_else(bad)
                    }
                })
                .collect::<Result<_, _>>()?,
        ),
        Some("utf8") => ColumnData::Utf8(
            a.iter()
                .map(|x| {
                    if x.is_null() {
                        Ok(None)
                    } else {
                        x.as_str().map(|s| Some(s.to_string())).ok_or_else(bad)
                    }
                })
                .collect::<Result<_, _>>()?,
        ),
        _ => return Err(Error::Item(format!("unknown data column {name:?}"))),
    };
    Ok(Column {
        name: name.into(),
        data,
    })
}

fn column_value(c: &ColumnData) -> Value {
    match c {
        ColumnData::Float64(v) => json!(v),
        ColumnData::Int64(v) => json!(v),
        ColumnData::Utf8(v) => json!(v),
        ColumnData::Bool(v) => json!(v),
    }
}

pub fn from_json(text: &str) -> Result<Item, Error> {
    let d: Value = serde_json::from_str(text).map_err(|e| Error::Item(e.to_string()))?;
    if d["mneme"].as_str() != Some(FILE_FORMAT) {
        return Err(Error::Item(format!("not a {FILE_FORMAT} JSON item")));
    }
    let cols = d["data"]
        .as_object()
        .ok_or_else(|| Error::Item("no data".into()))?;
    // serde_json keeps object keys sorted; restore the file's (canonical) column order
    let mut columns: Vec<Column> = cols
        .iter()
        .map(|(k, v)| value_column(k, v))
        .collect::<Result<_, _>>()?;
    columns.sort_by_key(|c| crate::plot::COLUMNS.iter().position(|(n, _)| *n == c.name));
    Ok(Item {
        record: d["record"].clone(),
        description: d["description"].clone(),
        data: Table { columns },
    })
}

pub fn to_json(item: &Item) -> Result<String, Error> {
    let pretty = |v: &Value| serde_json::to_string_pretty(v).map(|s| s.replace('\n', "\n "));
    let e = |e: serde_json::Error| Error::Item(e.to_string());
    let cols: Vec<String> = item
        .data
        .columns
        .iter()
        .map(|c| {
            Ok(format!(
                "  {}: {}",
                serde_json::to_string(&c.name)?,
                serde_json::to_string(&column_value(&c.data))?
            ))
        })
        .collect::<Result<_, serde_json::Error>>()
        .map_err(e)?;
    Ok(format!(
        "{{\n \"mneme\": \"{FILE_FORMAT}\",\n \"record\": {},\n \"description\": {},\n \"data\": {{\n{}\n }}\n}}\n",
        pretty(&item.record).map_err(e)?,
        pretty(&item.description).map_err(e)?,
        cols.join(",\n")
    ))
}

// ------------------------------------------------------------------ Parquet

fn pq_err(e: impl std::fmt::Display) -> Error {
    Error::Item(format!("parquet: {e}"))
}

pub fn write_parquet(item: &Item, path: &Path) -> Result<(), Error> {
    let mut fields = Vec::new();
    let mut arrays: Vec<ArrayRef> = Vec::new();
    for c in &item.data.columns {
        let (dt, arr): (DataType, ArrayRef) = match &c.data {
            ColumnData::Float64(v) => (DataType::Float64, Arc::new(Float64Array::from(v.clone()))),
            ColumnData::Int64(v) => (DataType::Int64, Arc::new(Int64Array::from(v.clone()))),
            ColumnData::Utf8(v) => (DataType::Utf8, Arc::new(StringArray::from(v.clone()))),
            ColumnData::Bool(v) => (DataType::Boolean, Arc::new(BooleanArray::from(v.clone()))),
        };
        fields.push(Field::new(&c.name, dt, c.name != "series"));
        arrays.push(arr);
    }
    let schema = Arc::new(Schema::new(fields));
    let batch = RecordBatch::try_new(schema.clone(), arrays).map_err(pq_err)?;
    let kv =
        |k: &str, v: &Value| KeyValue::new(k.to_string(), serde_json::to_string(v).expect("json"));
    let props = WriterProperties::builder()
        .set_compression(Compression::ZSTD(ZstdLevel::default()))
        .set_statistics_enabled(EnabledStatistics::None)
        .set_key_value_metadata(Some(vec![
            KeyValue::new(META_FORMAT.to_string(), FILE_FORMAT.to_string()),
            kv(META_RECORD, &item.record),
            kv(META_DESCRIPTION, &item.description),
        ]))
        .build();
    let opts = ArrowWriterOptions::new()
        .with_properties(props)
        .with_skip_arrow_metadata(true);
    let file = File::create(path)?;
    let mut w = ArrowWriter::try_new_with_options(file, schema, opts).map_err(pq_err)?;
    w.write(&batch).map_err(pq_err)?;
    w.close().map_err(pq_err)?;
    Ok(())
}

fn array_column(name: &str, a: &dyn Array) -> Result<ColumnData, Error> {
    let bad = || {
        Error::Item(format!(
            "column {name:?} has an unexpected Arrow type {:?}",
            a.data_type()
        ))
    };
    Ok(match a.data_type() {
        DataType::Float64 => {
            let a = a.as_any().downcast_ref::<Float64Array>().ok_or_else(bad)?;
            ColumnData::Float64(a.iter().collect())
        }
        DataType::Int64 => {
            let a = a.as_any().downcast_ref::<Int64Array>().ok_or_else(bad)?;
            ColumnData::Int64(a.iter().collect())
        }
        DataType::Utf8 => {
            let a = a.as_any().downcast_ref::<StringArray>().ok_or_else(bad)?;
            ColumnData::Utf8(a.iter().map(|x| x.map(str::to_string)).collect())
        }
        DataType::Boolean => {
            let a = a.as_any().downcast_ref::<BooleanArray>().ok_or_else(bad)?;
            ColumnData::Bool(a.iter().collect())
        }
        _ => return Err(bad()),
    })
}

fn extend(into: &mut ColumnData, more: ColumnData) {
    match (into, more) {
        (ColumnData::Float64(a), ColumnData::Float64(b)) => a.extend(b),
        (ColumnData::Int64(a), ColumnData::Int64(b)) => a.extend(b),
        (ColumnData::Utf8(a), ColumnData::Utf8(b)) => a.extend(b),
        (ColumnData::Bool(a), ColumnData::Bool(b)) => a.extend(b),
        _ => unreachable!("one schema per file"),
    }
}

pub fn read_parquet(path: &Path) -> Result<Item, Error> {
    let opts = ArrowReaderOptions::new().with_skip_arrow_metadata(true);
    let b = ParquetRecordBatchReaderBuilder::try_new_with_options(File::open(path)?, opts)
        .map_err(pq_err)?;
    let mut meta = Map::new();
    for kv in b
        .metadata()
        .file_metadata()
        .key_value_metadata()
        .into_iter()
        .flatten()
    {
        meta.insert(kv.key.clone(), json!(kv.value.clone().unwrap_or_default()));
    }
    if meta.get(META_FORMAT).and_then(Value::as_str) != Some(FILE_FORMAT) {
        return Err(Error::Item(
            "Parquet file carries no Mneme record (mneme.format missing): \
                                the data has been separated from its record"
                .into(),
        ));
    }
    let parse = |k: &str| -> Result<Value, Error> {
        serde_json::from_str(meta.get(k).and_then(Value::as_str).unwrap_or(""))
            .map_err(|e| Error::Item(format!("{k}: {e}")))
    };
    let (record, description) = (parse(META_RECORD)?, parse(META_DESCRIPTION)?);
    let schema = b.schema().clone();
    let mut columns: Vec<Column> = Vec::new();
    for batch in b.build().map_err(pq_err)? {
        let batch = batch.map_err(pq_err)?;
        for (i, f) in schema.fields().iter().enumerate() {
            let data = array_column(f.name(), batch.column(i).as_ref())?;
            match columns.get_mut(i) {
                Some(c) => extend(&mut c.data, data),
                None => columns.push(Column {
                    name: f.name().clone(),
                    data,
                }),
            }
        }
    }
    if columns.is_empty() {
        for f in schema.fields() {
            let empty = match f.data_type() {
                DataType::Float64 => ColumnData::Float64(vec![]),
                DataType::Utf8 => ColumnData::Utf8(vec![]),
                DataType::Boolean => ColumnData::Bool(vec![]),
                _ => ColumnData::Int64(vec![]),
            };
            columns.push(Column {
                name: f.name().clone(),
                data: empty,
            });
        }
    }
    Ok(Item {
        record,
        description,
        data: Table { columns },
    })
}

// ------------------------------------------------------------------ files

/// Read an item file (format sniffed from its first bytes) and verify it.
pub fn read(path: impl AsRef<Path>) -> Result<Item, Error> {
    let item = read_unverified(path)?;
    item.verify()?;
    Ok(item)
}

/// Read without verifying, to inspect a broken file.
pub fn read_unverified(path: impl AsRef<Path>) -> Result<Item, Error> {
    let path = path.as_ref();
    let bytes = std::fs::read(path)?;
    if bytes.starts_with(b"PAR1") {
        read_parquet(path)
    } else if bytes.trim_ascii_start().starts_with(b"{") {
        from_json(std::str::from_utf8(&bytes).map_err(|e| Error::Item(e.to_string()))?)
    } else {
        Err(Error::Item(format!(
            "{}: neither a Parquet nor a JSON item file",
            path.display()
        )))
    }
}

/// Verify and write; the format follows the suffix (.mneme.json or .mneme.parquet).
pub fn write(item: &Item, path: impl AsRef<Path>) -> Result<(), Error> {
    let path = path.as_ref();
    item.verify()?;
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
    if name.ends_with(JSON_SUFFIX) {
        std::fs::write(path, to_json(item)?)?;
        Ok(())
    } else if name.ends_with(PARQUET_SUFFIX) {
        write_parquet(item, path)
    } else {
        Err(Error::Item(format!(
            "{}: use a {JSON_SUFFIX} or {PARQUET_SUFFIX} suffix",
            path.display()
        )))
    }
}
