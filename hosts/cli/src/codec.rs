use host_api::{Codec, Object, Value};
use serde::de::{Deserialize, Deserializer, Error, MapAccess, SeqAccess, Visitor};
use sha2::{Digest, Sha256};
use std::fmt;

pub struct Json;
impl Codec for Json {
    fn sha256(&self, bytes: &[u8]) -> String {
        format!("{:x}", Sha256::digest(bytes))
    }
    fn encode(&self, value: &Value) -> Vec<u8> {
        serde_json::to_vec(&to_json(value)).expect("closed value representation")
    }
}

pub fn to_json(value: &Value) -> serde_json::Value {
    match value {
        Value::Null => serde_json::Value::Null,
        Value::Bool(b) => (*b).into(),
        Value::Int(n) => (*n).into(),
        Value::Text(s) => s.clone().into(),
        Value::List(a) => serde_json::Value::Array(a.iter().map(to_json).collect()),
        Value::Object(m) => {
            serde_json::Value::Object(m.iter().map(|(k, v)| (k.clone(), to_json(v))).collect())
        }
    }
}

// Reject duplicate keys and fractional numbers before policy sees a request.
struct Strict(Value);
struct StrictVisitor;
impl<'de> Deserialize<'de> for Strict {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        d.deserialize_any(StrictVisitor)
    }
}
impl<'de> Visitor<'de> for StrictVisitor {
    type Value = Strict;
    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("BE integer JSON")
    }
    fn visit_i64<E: Error>(self, n: i64) -> Result<Strict, E> {
        Ok(Strict(n.into()))
    }
    fn visit_u64<E: Error>(self, n: u64) -> Result<Strict, E> {
        Ok(Strict(i64::try_from(n).map_err(E::custom)?.into()))
    }
    fn visit_bool<E: Error>(self, b: bool) -> Result<Strict, E> {
        Ok(Strict(b.into()))
    }
    fn visit_str<E: Error>(self, s: &str) -> Result<Strict, E> {
        Ok(Strict(s.into()))
    }
    fn visit_unit<E: Error>(self) -> Result<Strict, E> {
        Ok(Strict(Value::Null))
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Strict, A::Error> {
        let mut list = vec![];
        while let Some(Strict(item)) = seq.next_element()? {
            list.push(item);
        }
        Ok(Strict(list.into()))
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Strict, A::Error> {
        let mut result = Object::new();
        while let Some((key, Strict(value))) = map.next_entry::<String, Strict>()? {
            if result.insert(key, value).is_some() {
                return Err(A::Error::custom("duplicate key"));
            }
        }
        Ok(Strict(result.into()))
    }
}
pub fn parse(raw: &[u8]) -> host_api::Result<Value> {
    serde_json::from_slice::<Strict>(raw)
        .map(|s| s.0)
        .map_err(|e| {
            host_api::error(
                "INVALID_JSON",
                format!("line {} column {}", e.line(), e.column()),
            )
        })
}
