//! The record, schema `mneme/record/1` (see `src/mneme/record.py` for the rules).
//!
//! Records are kept as `serde_json::Value` so that what is hashed is exactly what was stored.

use serde_json::{Map, Value, json};

use crate::Error;
use crate::canon::json_hash;

pub const RECORD_SCHEMA: &str = "mneme/record/1";
pub const STAGES: &[&str] = &["generated", "read", "extracted"];
/// How the numbers were obtained, per stage (`core.method.name`). A vocabulary that grows; keep
/// it equal to `METHODS` in `src/mneme/record.py`. Extracted items must name one.
pub const METHODS: &[(&str, &[&str])] = &[
    ("extracted", &["direct", "estimated"]),
    ("read", &[]),
    ("generated", &[]),
];
pub const LEVELS: &[&str] = &["open", "internal", "restricted"];
pub const SOURCE_KINDS: &[&str] = &["item", "document", "generator", "dataset", "other"];
pub const LINK_RELS: &[&str] = &[
    "derived_from",
    "extracted_from",
    "truth_of",
    "same_as",
    "supersedes",
    "compared_with",
    "rendered_as",
    "cites",
];

fn err<T>(msg: impl Into<String>) -> Result<T, Error> {
    Err(Error::Record(msg.into()))
}

fn s<'a>(v: &'a Value, k: &str) -> Option<&'a str> {
    v.get(k).and_then(Value::as_str)
}

/// Check `core.method` against the vocabulary of the stage.
pub fn check_method(stage: &str, method: Option<&Value>) -> Result<(), Error> {
    let vocab = METHODS
        .iter()
        .find(|(st, _)| *st == stage)
        .map(|(_, v)| *v)
        .unwrap_or(&[]);
    let Some(m) = method else {
        return if stage == "extracted" {
            err("an extracted item needs a method")
        } else {
            Ok(())
        };
    };
    let Some(obj) = m.as_object() else {
        return err("method is {\"name\": .., \"detail\": ..}");
    };
    if obj.keys().any(|k| k != "name" && k != "detail") {
        return err("method is {\"name\": .., \"detail\": ..}");
    }
    let name = s(m, "name").unwrap_or("");
    if !vocab.contains(&name) {
        return err(format!("method {name:?} is not a {stage} method"));
    }
    if obj.get("detail").is_some_and(|d| !d.is_string()) {
        return err("method detail is free text");
    }
    Ok(())
}

pub fn empty_labels() -> Value {
    json!({"confidentiality": {"level": "internal", "groups": []}, "signoffs": [], "links": [],
           "licence": null, "retention": null})
}

pub fn check_confidentiality(c: &Value) -> Result<(), Error> {
    let level = s(c, "level").unwrap_or("");
    if !LEVELS.contains(&level) {
        return err(format!("confidentiality level {level:?} unknown"));
    }
    let groups: Vec<&str> = c
        .get("groups")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).collect())
        .unwrap_or_default();
    if level == "open" && !groups.is_empty() {
        return err("an open item has no access groups");
    }
    if level != "open" && groups.is_empty() {
        return err(format!("a {level} item needs at least one access group"));
    }
    if groups.windows(2).any(|w| w[0] >= w[1]) {
        return err("access groups must be sorted and unique");
    }
    Ok(())
}

fn arr<'a>(labels: &'a mut Value, k: &str) -> &'a mut Vec<Value> {
    labels[k].as_array_mut().expect("labels arrays")
}

/// Apply one log entry to labels (as `mneme.record.apply`).
pub fn apply(labels: &Value, entry: &Value) -> Result<Value, Error> {
    let mut lab = labels.clone();
    let empty = Map::new();
    let d = entry
        .get("data")
        .and_then(Value::as_object)
        .unwrap_or(&empty);
    let by = s(entry, "by").unwrap_or("");
    match s(entry, "action").unwrap_or("") {
        "create" => {
            lab = empty_labels();
            for (k, v) in d {
                if lab.get(k).is_none() {
                    return err(format!("create: unknown label {k:?}"));
                }
                lab[k] = v.clone();
            }
            check_confidentiality(&lab["confidentiality"])?;
            for l in lab["links"].as_array().into_iter().flatten() {
                if !LINK_RELS.contains(&s(l, "rel").unwrap_or("")) {
                    return err("unknown link rel");
                }
            }
        }
        "signoff" => {
            let Some(tag) = d
                .get("tag")
                .and_then(Value::as_str)
                .filter(|t| !t.is_empty())
            else {
                return err("signoff needs a tag");
            };
            if arr(&mut lab, "signoffs")
                .iter()
                .any(|x| s(x, "tag") == Some(tag) && s(x, "by") == Some(by))
            {
                return err(format!("{by:?} already signed off {tag:?}"));
            }
            let mut so = json!({"tag": tag, "by": by, "at": entry["at"], "seq": entry["seq"]});
            for k in ["role", "note"] {
                if let Some(v) = d.get(k).and_then(Value::as_str).filter(|v| !v.is_empty()) {
                    so[k] = json!(v);
                }
            }
            arr(&mut lab, "signoffs").push(so);
        }
        "revoke" => {
            let signer = d
                .get("signer")
                .and_then(Value::as_str)
                .unwrap_or(by)
                .to_string();
            let tag = d.get("tag").and_then(Value::as_str).map(str::to_string);
            let v = arr(&mut lab, "signoffs");
            let n = v.len();
            v.retain(|x| !(s(x, "tag") == tag.as_deref() && s(x, "by") == Some(signer.as_str())));
            if v.len() == n {
                return err(format!("no signoff {tag:?} by {signer:?} to revoke"));
            }
        }
        "classify" => {
            let c = json!({"level": d.get("level").cloned().unwrap_or(Value::Null),
                           "groups": d.get("groups").cloned().unwrap_or(json!([]))});
            check_confidentiality(&c)?;
            lab["confidentiality"] = c;
        }
        "link" => {
            if !LINK_RELS.contains(&d.get("rel").and_then(Value::as_str).unwrap_or("")) {
                return err("unknown link rel");
            }
            let l =
                json!({"rel": d["rel"], "target": d.get("target").cloned().unwrap_or(Value::Null)});
            let v = arr(&mut lab, "links");
            if !v.contains(&l) {
                v.push(l);
            }
        }
        "unlink" => {
            let l = json!({"rel": d.get("rel").cloned().unwrap_or(Value::Null),
                           "target": d.get("target").cloned().unwrap_or(Value::Null)});
            let v = arr(&mut lab, "links");
            let Some(i) = v.iter().position(|x| *x == l) else {
                return err("no such link to remove");
            };
            v.remove(i);
        }
        "set" => {
            for (k, v) in d {
                if k != "licence" && k != "retention" {
                    return err(format!("'set' can change licence and retention, not {k:?}"));
                }
                lab[k] = v.clone();
            }
        }
        a => return err(format!("unknown action {a:?}")),
    }
    Ok(lab)
}

fn entry_hash(entry: &Value) -> Result<String, Error> {
    let mut e = entry.as_object().cloned().unwrap_or_default();
    e.remove("hash");
    json_hash(&Value::Object(e))
}

/// The hash log entry 0 points back to: id and core.
pub fn anchor(rec: &Value) -> Result<String, Error> {
    json_hash(&json!({"id": rec["id"], "core": rec["core"]}))
}

/// Check schema, hash chain, and that labels are what the log says.
pub fn verify(rec: &Value) -> Result<(), Error> {
    if s(rec, "schema") != Some(RECORD_SCHEMA) {
        return err(format!("not a {RECORD_SCHEMA} record"));
    }
    if !STAGES.contains(
        &rec["core"]
            .get("stage")
            .and_then(Value::as_str)
            .unwrap_or(""),
    ) {
        return err("unknown stage");
    }
    let log = rec
        .get("log")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    if log.first().and_then(|e| s(e, "action")) != Some("create") {
        return err("log must start with a 'create' entry");
    }
    let mut prev = anchor(rec)?;
    let mut labels = empty_labels();
    for (i, e) in log.iter().enumerate() {
        if e.get("seq").and_then(Value::as_u64) != Some(i as u64) {
            return err(format!("log entry {i} has the wrong seq"));
        }
        if s(e, "prev") != Some(prev.as_str()) {
            return err(format!(
                "log entry {i} does not chain to the one before (or to the core)"
            ));
        }
        let h = entry_hash(e)?;
        if s(e, "hash") != Some(h.as_str()) {
            return err(format!("log entry {i} hash does not match its content"));
        }
        if i > 0 && s(e, "action") == Some("create") {
            return err(format!("log entry {i}: an item is created once"));
        }
        labels = apply(&labels, e)?;
        prev = h;
    }
    if Some(&labels) != rec.get("labels") {
        return err("labels differ from what the log says");
    }
    Ok(())
}

/// Hash of the last log entry.
pub fn head(rec: &Value) -> Option<&str> {
    rec["log"].as_array()?.last().and_then(|e| s(e, "hash"))
}

/// What a producer says about a new item; see [`new_record`].
#[derive(Debug, Clone)]
pub struct Origin {
    /// "generated", "read" or "extracted"
    pub stage: String,
    /// How the numbers were obtained: {"name": "direct" | "estimated", "detail": ".."};
    /// required for extracted items, see [`METHODS`].
    pub method: Option<Value>,
    /// {"tool": .., "version": .., "run": .., "agent": .., "operator": ..}
    pub producer: Value,
    /// [{"kind": "document" | "item" | "generator" | "dataset" | "other", ..}]
    pub sources: Vec<Value>,
    /// Initial labels: "confidentiality" (required), and optionally "links", "licence", "retention".
    pub labels: Value,
    pub title: Option<String>,
    /// Who creates the item (defaults to the producer tool when empty).
    pub by: String,
    /// RFC 3339 UTC, e.g. "2026-12-07T09:00:00Z".
    pub at: String,
}

/// A new record with its `create` log entry.
pub fn new_record(item_id: &str, content_schema: &str, o: &Origin) -> Result<Value, Error> {
    if !STAGES.contains(&o.stage.as_str()) {
        return err(format!("stage {:?} unknown", o.stage));
    }
    let Some(tool) = s(&o.producer, "tool").filter(|t| !t.is_empty()) else {
        return err("producer needs a 'tool'");
    };
    check_method(&o.stage, o.method.as_ref())?;
    for src in &o.sources {
        if !SOURCE_KINDS.contains(&s(src, "kind").unwrap_or("")) {
            return err("unknown source kind");
        }
    }
    let mut lab = empty_labels();
    for (k, v) in o.labels.as_object().into_iter().flatten() {
        lab[k] = v.clone();
    }
    let mut core = json!({"type": "plot", "content_schema": content_schema, "stage": o.stage,
                          "created": o.at, "producer": o.producer, "sources": o.sources});
    if let Some(m) = &o.method {
        core["method"] = m.clone();
    }
    if let Some(t) = o.title.as_deref().filter(|t| !t.is_empty()) {
        core["title"] = json!(t);
    }
    let by = if o.by.is_empty() {
        tool.to_string()
    } else {
        o.by.clone()
    };
    let mut rec =
        json!({"schema": RECORD_SCHEMA, "id": item_id, "core": core, "labels": {}, "log": []});
    append(&mut rec, "create", lab, &by, &o.at)?;
    Ok(rec)
}

fn append(rec: &mut Value, action: &str, data: Value, by: &str, at: &str) -> Result<(), Error> {
    let log = rec["log"].as_array().cloned().unwrap_or_default();
    let prev = match log.last() {
        Some(e) => e["hash"].clone(),
        None => json!(anchor(rec)?),
    };
    let mut entry =
        json!({"seq": log.len(), "at": at, "by": by, "action": action, "data": data, "prev": prev});
    let base = if log.is_empty() {
        empty_labels()
    } else {
        rec["labels"].clone()
    };
    let labels = apply(&base, &entry)?;
    entry["hash"] = json!(entry_hash(&entry)?);
    rec["log"].as_array_mut().expect("log").push(entry);
    rec["labels"] = labels;
    Ok(())
}

/// A copy of `rec` with one more log entry (signoff, revoke, classify, link, unlink, set).
pub fn amend(rec: &Value, action: &str, data: Value, by: &str, at: &str) -> Result<Value, Error> {
    if action == "create" {
        return err("an item is created once");
    }
    verify(rec)?;
    let mut out = rec.clone();
    append(&mut out, action, data, by, at)?;
    Ok(out)
}
