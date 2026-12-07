//! The shared examples in tests/conformance: same ids, hashes and verdicts as Python.

use std::path::PathBuf;

use mneme::{
    Axis, Column, ColumnData, Origin, Panel, PlotDescription, Series, Table, canon, read, write,
};
use serde_json::{Value, json};

fn dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/conformance")
}

fn expected() -> Value {
    serde_json::from_str(&std::fs::read_to_string(dir().join("expected.json")).unwrap()).unwrap()
}

#[test]
fn numbers_match_rfc8785_and_python() {
    for pair in expected()["numbers"].as_array().unwrap() {
        let v = pair[0].as_f64().unwrap();
        assert_eq!(
            canon::number(v).unwrap(),
            pair[1].as_str().unwrap(),
            "{v:e}"
        );
    }
    assert!(canon::number(f64::NAN).is_err());
}

#[test]
fn examples_read_verify_and_match() {
    let exp = expected();
    for (name, e) in exp["items"].as_object().unwrap() {
        for fmt in ["json", "parquet"] {
            let item = read(dir().join(format!("{name}.mneme.{fmt}")))
                .unwrap_or_else(|err| panic!("{name}.{fmt}: {err}"));
            assert_eq!(item.id(), e["id"].as_str().unwrap(), "{name}.{fmt}");
            assert_eq!(
                mneme::record::head(&item.record),
                e["head"].as_str(),
                "{name}.{fmt}"
            );
            assert_eq!(item.data.n_rows() as u64, e["rows"].as_u64().unwrap());
            let cols: Vec<&str> = item.data.columns.iter().map(|c| c.name.as_str()).collect();
            let want: Vec<&str> = e["columns"]
                .as_array()
                .unwrap()
                .iter()
                .map(|c| c.as_str().unwrap())
                .collect();
            assert_eq!(cols, want);
        }
    }
}

#[test]
fn roundtrip_through_rust_writers() {
    let tmp = std::env::temp_dir().join(format!("mneme-rs-{}", std::process::id()));
    std::fs::create_dir_all(&tmp).unwrap();
    for name in expected()["items"].as_object().unwrap().keys() {
        let item = read(dir().join(format!("{name}.mneme.json"))).unwrap();
        for suf in ["mneme.json", "mneme.parquet"] {
            let p = tmp.join(format!("{name}.{suf}"));
            write(&item, &p).unwrap();
            assert_eq!(read(&p).unwrap(), item, "{name}.{suf}");
        }
    }
    std::fs::remove_dir_all(&tmp).ok();
}

#[test]
fn tampering_is_detected() {
    let item = read(dir().join("markers_extracted.mneme.json")).unwrap();
    let mut bad = item.clone();
    bad.record["labels"]["confidentiality"] = json!({"level": "open", "groups": []});
    assert!(bad.verify().is_err());
    let mut bad = item.clone();
    if let ColumnData::Float64(v) = &mut bad.data.columns[2].data {
        v[0] = Some(v[0].unwrap() + 1.0);
    }
    assert!(
        bad.verify()
            .unwrap_err()
            .to_string()
            .contains("does not match record id")
    );
    let mut bad = item.clone();
    bad.record["log"].as_array_mut().unwrap().pop();
    assert!(bad.verify().is_err());
}

#[test]
fn make_sign_and_classify() {
    let d = PlotDescription::new(
        "line",
        vec![Panel {
            x: Axis::new("x [mm]"),
            y: Axis::new("y"),
            ..Default::default()
        }],
        vec![Series::new("s", "line")],
    );
    let data = Table {
        columns: vec![
            Column {
                name: "series".into(),
                data: ColumnData::Int64(vec![Some(0); 3]),
            },
            Column {
                name: "x".into(),
                data: ColumnData::Float64(vec![Some(0.0), Some(1.0), Some(2.0)]),
            },
            Column {
                name: "y".into(),
                data: ColumnData::Float64(vec![Some(1.0), Some(2.0), Some(3.0)]),
            },
        ],
    };
    let origin = Origin {
        stage: "extracted".into(),
        method: Some(json!({"name": "estimated", "detail": "raster"})),
        producer: json!({"tool": "lynceus", "version": "0.1.0"}),
        sources: vec![json!({"kind": "document", "id": "doc-1", "locator": {"page": 3}})],
        labels: json!({"confidentiality": {"level": "internal", "groups": ["itk"]}}),
        title: None,
        by: String::new(),
        at: "2026-12-07T00:00:00Z".into(),
    };
    let item = mneme::plot_item(&d, data, &origin).unwrap();
    item.verify().unwrap();
    let t = "2026-12-07T01:00:00Z";
    let signed = item
        .amend("signoff", json!({"tag": "approved"}), "alice", t)
        .unwrap();
    assert_eq!(signed.id(), item.id());
    assert!(
        signed
            .amend("signoff", json!({"tag": "approved"}), "alice", t)
            .is_err()
    );
    assert!(
        signed
            .amend(
                "classify",
                json!({"level": "restricted", "groups": []}),
                "alice",
                t
            )
            .is_err()
    );
    let r = signed
        .amend(
            "classify",
            json!({"level": "restricted", "groups": ["itk"]}),
            "alice",
            t,
        )
        .unwrap();
    r.verify().unwrap();
    assert_eq!(r.record["log"].as_array().unwrap().len(), 3);
}

#[test]
fn rules_match_python() {
    let d = PlotDescription::new(
        "hist",
        vec![Panel::default()],
        vec![Series::new("h", "hist")],
    );
    let data = Table {
        columns: vec![
            Column {
                name: "series".into(),
                data: ColumnData::Int64(vec![Some(0)]),
            },
            Column {
                name: "y".into(),
                data: ColumnData::Float64(vec![Some(1.0)]),
            },
        ],
    };
    let o = Origin {
        stage: "generated".into(),
        method: None,
        producer: json!({"tool": "t"}),
        sources: vec![],
        labels: json!({"confidentiality": {"level": "open", "groups": []}}),
        title: None,
        by: String::new(),
        at: "2026-12-07T00:00:00Z".into(),
    };
    let e = mneme::plot_item(&d, data, &o).unwrap_err().to_string();
    assert!(e.contains("needs column \"x_lo\""), "{e}");
}

#[test]
fn method_vocabulary() {
    let item = read(dir().join("markers_extracted.mneme.json")).unwrap();
    assert_eq!(item.record["core"]["method"]["name"], "direct");
    assert!(mneme::record::check_method("extracted", None).is_err());
    assert!(mneme::record::check_method("extracted", Some(&json!({"name": "guessed"}))).is_err());
    assert!(mneme::record::check_method("read", Some(&json!({"name": "direct"}))).is_err());
    assert!(mneme::record::check_method("generated", None).is_ok());
    let mut bad = item.clone();
    bad.record["core"]["method"]["name"] = json!("estimated");
    assert!(bad.verify().is_err());
}
