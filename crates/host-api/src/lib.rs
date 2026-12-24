//! Values and capabilities crossing the trusted platform boundary.
//! No platform implementation, serializer, plug-in SDK or global singleton.
#![forbid(unsafe_code)]

use std::{collections::BTreeMap, ops::Index};

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub enum Value {
    #[default]
    Null,
    Bool(bool),
    Int(i64),
    Text(String),
    List(Vec<Value>),
    Object(BTreeMap<String, Value>),
}

pub type Object = BTreeMap<String, Value>;
pub type Result<T> = std::result::Result<T, Error>;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Error {
    pub code: &'static str,
    pub detail: String,
}

pub fn error(code: &'static str, detail: impl Into<String>) -> Error {
    Error {
        code,
        detail: detail.into(),
    }
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{} {}", self.code, self.detail)
    }
}
impl std::error::Error for Error {}

impl From<i64> for Value {
    fn from(n: i64) -> Self {
        Self::Int(n)
    }
}
impl From<i32> for Value {
    fn from(n: i32) -> Self {
        Self::Int(n.into())
    }
}
impl From<String> for Value {
    fn from(s: String) -> Self {
        Self::Text(s)
    }
}
impl From<&str> for Value {
    fn from(s: &str) -> Self {
        Self::Text(s.into())
    }
}
impl From<&String> for Value {
    fn from(s: &String) -> Self {
        Self::Text(s.clone())
    }
}
impl From<&Value> for Value {
    fn from(v: &Value) -> Self {
        v.clone()
    }
}
impl From<bool> for Value {
    fn from(b: bool) -> Self {
        Self::Bool(b)
    }
}
impl From<Vec<Value>> for Value {
    fn from(items: Vec<Value>) -> Self {
        Self::List(items)
    }
}
impl From<Object> for Value {
    fn from(m: Object) -> Self {
        Self::Object(m)
    }
}
impl<T: Into<Self>> From<Option<T>> for Value {
    fn from(v: Option<T>) -> Self {
        v.map(Into::into).unwrap_or_default()
    }
}

#[macro_export]
macro_rules! obj {
    ($($name:expr => $v:expr),+ $(,)?) => {
        $crate::Value::Object($crate::Object::from([$(($name.to_string(), $crate::Value::from($v))),+]))
    };
    () => { $crate::Value::Object($crate::Object::new()) };
}

impl Index<&str> for Value {
    type Output = Value;
    fn index(&self, key: &str) -> &Self::Output {
        if let Self::Object(m) = self {
            m.get(key).unwrap_or(&Self::Null)
        } else {
            &Self::Null
        }
    }
}

impl Value {
    pub fn is_null(&self) -> bool {
        *self == Self::Null
    }
    pub fn flag(&self) -> bool {
        *self == Self::Bool(true)
    }
    pub fn text(&self) -> &str {
        if let Self::Text(s) = self { s } else { "" }
    }
    pub fn string(&self) -> Result<&str> {
        if let Self::Text(s) = self {
            Ok(s)
        } else {
            Err(error("BAD_TYPE", "string"))
        }
    }
    pub fn int(&self) -> Result<i64> {
        if let Self::Int(n) = self {
            Ok(*n)
        } else {
            Err(error("BAD_TYPE", "integer"))
        }
    }
    pub fn list(&self) -> Result<&[Value]> {
        if let Self::List(a) = self {
            Ok(a)
        } else {
            Err(error("BAD_TYPE", "list"))
        }
    }
    pub fn map(&self) -> Result<&Object> {
        if let Self::Object(m) = self {
            Ok(m)
        } else {
            Err(error("BAD_TYPE", "object"))
        }
    }
    pub fn has_exact(&self, keys: &[&str]) -> bool {
        self.map()
            .is_ok_and(|m| m.len() == keys.len() && keys.iter().all(|k| m.contains_key(*k)))
    }
    pub fn put(&mut self, key: &str, value: impl Into<Self>) {
        match self {
            Self::Object(m) => {
                m.insert(key.into(), value.into());
            }
            _ => panic!("internal non-object builder"),
        }
    }
    pub fn with(mut self, key: &str, value: impl Into<Self>) -> Self {
        self.put(key, value);
        self
    }
    pub fn contains(&self, v: &str) -> bool {
        self.list().is_ok_and(|a| a.iter().any(|x| x.text() == v))
    }
}

/// SHA-256 of the agreed canonical representation. The core selects the data.
pub trait Codec {
    fn sha256(&self, bytes: &[u8]) -> String;
    fn encode(&self, value: &Value) -> Vec<u8>;
    fn digest(&self, value: &Value) -> String {
        self.sha256(&self.encode(value))
    }
}

/// Returned only after the local commit has been durably acknowledged.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Position {
    pub seq: i64,
    pub hash: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Guard {
    pub epoch: i64,
    pub approval: String,
    pub expires: i64,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Write {
    Append,
    /// The store must re-read the grant and version inside the write transaction.
    Protected(Guard),
    /// Installs an independently authorized administrative decision with its record.
    Authority {
        previous: i64,
        next: Value,
    },
}

pub trait Journal {
    fn tip(&self) -> Result<(i64, String, i64)>;
    fn after(&self, seq: i64) -> Result<Vec<Value>>;
    fn authority(&self) -> Result<Value>;
    fn persist(&mut self, record: &Value, operation: Write) -> Result<Position>;
}

pub trait Platform {
    fn host_name(&self) -> &'static str;
    fn now_ms(&self) -> i64;
    fn monotonic_ms(&self) -> i64;
    fn artifact(&self, provider: &str) -> Result<String>;
    fn start(&mut self, descriptor: &Value) -> Result<()>;
    fn stop(&mut self, provider: &str) -> Result<()>;
    fn dispatch(&mut self, provider: &str, message: &Value, timeout_ms: i64) -> Result<Value>;
    fn barrier(&mut self, point: &str, context: &Value) -> Result<()>;
    fn observe(&mut self, observation: Value) -> Result<()>;
}

pub trait Host: Codec + Journal + Platform {}
impl<T: Codec + Journal + Platform> Host for T {}
