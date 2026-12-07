//! Canonical bytes and hashes; must match `mneme.canon` in Python byte for byte.

use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::Error;

/// Domain prefix of the content hash.
pub const CONTENT_DOMAIN: &[u8] = b"mneme/content/1\x00";

/// ECMAScript `Number::toString` for a finite double (RFC 8785, 3.2.2.3).
pub fn number(v: f64) -> Result<String, Error> {
    if !v.is_finite() {
        return Err(Error::Canon(format!(
            "non-finite number {v} has no canonical JSON form"
        )));
    }
    if v == 0.0 {
        return Ok("0".into());
    }
    // `{:e}` gives the shortest round-trip digits, like Python's repr: "1.5e16", "1e-7".
    let s = format!("{:e}", v.abs());
    let (mant, exp) = s.split_once('e').expect("{:e} has an exponent");
    let exp: i32 = exp.parse().expect("integer exponent");
    let digits: String = mant.chars().filter(|c| *c != '.').collect();
    let digits = digits.trim_end_matches('0');
    let digits = if digits.is_empty() { "0" } else { digits };
    let k = digits.len() as i32;
    let n = exp + 1; // value = 0.digits * 10^n
    let body = if k <= n && n <= 21 {
        format!("{digits}{}", "0".repeat((n - k) as usize))
    } else if 0 < n && n <= 21 {
        format!("{}.{}", &digits[..n as usize], &digits[n as usize..])
    } else if -6 < n && n <= 0 {
        format!("0.{}{digits}", "0".repeat((-n) as usize))
    } else {
        let e = n - 1;
        let m = if k == 1 {
            digits.to_string()
        } else {
            format!("{}.{}", &digits[..1], &digits[1..])
        };
        format!("{m}e{}{}", if e >= 0 { "+" } else { "-" }, e.abs())
    };
    Ok(if v < 0.0 { format!("-{body}") } else { body })
}

fn string(s: &str, out: &mut String) {
    // serde_json escapes exactly what RFC 8785 requires (", \, control characters).
    out.push_str(&serde_json::to_string(s).expect("string serialises"));
}

fn canon(v: &Value, out: &mut String) -> Result<(), Error> {
    match v {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(n) => {
            let f = n
                .as_f64()
                .ok_or_else(|| Error::Canon(format!("number {n} not representable")))?;
            out.push_str(&number(f)?);
        }
        Value::String(s) => string(s, out),
        Value::Array(a) => {
            out.push('[');
            for (i, x) in a.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                canon(x, out)?;
            }
            out.push(']');
        }
        Value::Object(m) => {
            let mut keys: Vec<&String> = m.keys().collect();
            keys.sort_by(|a, b| a.encode_utf16().cmp(b.encode_utf16()));
            out.push('{');
            for (i, k) in keys.into_iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                string(k, out);
                out.push(':');
                canon(&m[k], out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

/// RFC 8785 canonical JSON, UTF-8.
pub fn canonical_json(v: &Value) -> Result<Vec<u8>, Error> {
    let mut out = String::new();
    canon(v, &mut out)?;
    Ok(out.into_bytes())
}

pub fn sha256_hex(data: &[u8]) -> String {
    let d = Sha256::digest(data);
    d.iter().map(|b| format!("{b:02x}")).collect()
}

/// `sha256:<hex>` of the canonical JSON of `v`.
pub fn json_hash(v: &Value) -> Result<String, Error> {
    Ok(format!("sha256:{}", sha256_hex(&canonical_json(v)?)))
}
