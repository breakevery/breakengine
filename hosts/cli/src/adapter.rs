//! Concrete process capabilities and NDJSON controller observations.
use crate::{
    codec::{Json, parse},
    sandbox::{Child, MEMORY_LIMIT, WIRE_LIMIT},
    store::now,
};
use host_api::{Codec, Journal, Platform, Position, Result, Value, Write, error, obj};
use std::{
    collections::BTreeMap,
    fs,
    io::{self, BufRead, Read, Write as IoWrite},
    path::{Path, PathBuf},
    time::Instant,
};

pub fn emit(value: &Value) -> Result<()> {
    let mut out = io::stdout().lock();
    out.write_all(&Json.encode(value))
        .and_then(|_| out.write_all(b"\n"))
        .and_then(|_| out.flush())
        .map_err(|_| error("TRANSPORT_CLOSED", "stdout"))
}
pub fn line() -> Result<Option<Vec<u8>>> {
    let mut bytes = Vec::new();
    let count = io::stdin()
        .lock()
        .take(8193)
        .read_until(b'\n', &mut bytes)
        .map_err(|_| error("TRANSPORT_CLOSED", "stdin"))?;
    if count == 0 {
        return Ok(None);
    }
    if count > 8192 {
        return Err(error("TRANSPORT_LIMIT", "8192"));
    }
    Ok(Some(bytes))
}
pub fn digest_file(path: &Path) -> Result<String> {
    let meta = fs::metadata(path).map_err(|_| error("MISSING_ARTIFACT", "executable"))?;
    if !meta.is_file() || meta.len() > 64 * 1024 * 1024 {
        return Err(error("ARTIFACT_LIMIT", "64 MiB"));
    }
    let raw = fs::read(path).map_err(|_| error("MISSING_ARTIFACT", "executable"))?;
    Ok(Json.sha256(&raw))
}

pub struct Adapter<S, P> {
    pub journal: S,
    pub platform: P,
}

impl<S, P> Codec for Adapter<S, P> {
    fn sha256(&self, b: &[u8]) -> String {
        Json.sha256(b)
    }
    fn encode(&self, v: &Value) -> Vec<u8> {
        Json.encode(v)
    }
}
impl<S: Journal, P> Journal for Adapter<S, P> {
    fn after(&self, n: i64) -> Result<Vec<Value>> {
        self.journal.after(n)
    }
    fn authority(&self) -> Result<Value> {
        self.journal.authority()
    }
    fn tip(&self) -> Result<(i64, String, i64)> {
        self.journal.tip()
    }
    fn persist(&mut self, v: &Value, w: Write) -> Result<Position> {
        self.journal.persist(v, w)
    }
}
impl<S, P: Platform> Platform for Adapter<S, P> {
    fn host_name(&self) -> &'static str {
        self.platform.host_name()
    }
    fn now_ms(&self) -> i64 {
        self.platform.now_ms()
    }
    fn monotonic_ms(&self) -> i64 {
        self.platform.monotonic_ms()
    }
    fn artifact(&self, p: &str) -> Result<String> {
        self.platform.artifact(p)
    }
    fn start(&mut self, d: &Value) -> Result<()> {
        self.platform.start(d)
    }
    fn stop(&mut self, p: &str) -> Result<()> {
        self.platform.stop(p)
    }
    fn dispatch(&mut self, p: &str, m: &Value, ms: i64) -> Result<Value> {
        self.platform.dispatch(p, m, ms)
    }
    fn barrier(&mut self, p: &str, c: &Value) -> Result<()> {
        self.platform.barrier(p, c)
    }
    fn observe(&mut self, v: Value) -> Result<()> {
        self.platform.observe(v)
    }
}

pub struct Windows {
    epoch: Instant,
    pub primary: PathBuf,
    pub extra: Option<PathBuf>,
    pub gate: Option<String>,
    pub pinned_metadata: Vec<(PathBuf, String)>,
    children: BTreeMap<String, Child>,
    dispatches: i64,
}
impl Windows {
    pub fn new(primary: PathBuf, extra: Option<PathBuf>, gate: Option<String>) -> Self {
        Self {
            epoch: Instant::now(),
            primary,
            extra,
            gate,
            pinned_metadata: Vec::new(),
            children: BTreeMap::new(),
            dispatches: 0,
        }
    }
    fn file(&self, id: &str) -> &Path {
        if id.starts_with("test.")
            && let Some(path) = &self.extra
        {
            return path;
        }
        &self.primary
    }
    fn report_exit(&mut self, id: &str, reason: &str) -> Result<()> {
        let Some(child) = self.children.remove(id) else {
            return Err(error("PLUGIN_EXIT", id));
        };
        let code = child
            .wait(if reason == "SHUTDOWN" { 1000 } else { 100 })
            .or_else(|| child.terminate());
        emit(
            &obj! {"kind"=>"exit","instance"=>id,"pid"=>i64::from(child.pid),"reason"=>reason,
            "exit_code"=>code.map(i64::from),"reaped"=>code.is_some()},
        )?;
        match code {
            None => Err(error("REAP_FAILED", id)),
            Some(n) if n != 0 && reason == "SHUTDOWN" => Err(error("PLUGIN_EXIT", id)),
            _ => Ok(()),
        }
    }
}
impl Platform for Windows {
    fn host_name(&self) -> &'static str {
        "windows-cli"
    }
    fn now_ms(&self) -> i64 {
        now()
    }
    fn monotonic_ms(&self) -> i64 {
        self.epoch.elapsed().as_millis() as i64
    }
    fn artifact(&self, id: &str) -> Result<String> {
        for (path, expected) in &self.pinned_metadata {
            let valid = fs::metadata(path).is_ok_and(|m| m.is_file() && m.len() <= 262144)
                && fs::read(path)
                    .ok()
                    .and_then(|bytes| parse(&bytes).ok())
                    .is_some_and(|current| Json.digest(&current) == *expected);
            if !valid {
                return Err(error("PLAN_CHANGED", "metadata changed during execution"));
            }
        }
        digest_file(self.file(id))
    }
    fn start(&mut self, d: &Value) -> Result<()> {
        let id = d["id"].string()?;
        let mut child = Child::spawn(self.file(id), d["artifact"].string()?)?;
        emit(
            &obj! {"kind"=>"spawn","instance"=>id,"pid"=>i64::from(child.pid),"artifact"=>&d["artifact"],
            "container"=>"appcontainer","capabilities"=>0,"job_active_limit"=>1,"memory_bytes"=>MEMORY_LIMIT as i64,
            "frame_bytes"=>WIRE_LIMIT as i64,"inherited_pipes"=>2},
        )?;
        let commands = Value::List(
            d["commands"]
                .list()?
                .iter()
                .map(|c| c["name"].clone())
                .collect(),
        );
        let hello = obj! {"wire"=>1,"op"=>"activate","id"=>id,"version"=>&d["version"],"commands"=>&commands};
        let reply = child.rpc(Json.encode(&hello), 2000).and_then(|r| parse(&r));
        self.children.insert(id.to_owned(), child);
        let expected = hello.with("op", "ready");
        let failure = match reply {
            Ok(answer) if answer == expected => return Ok(()),
            Ok(_) => error("HANDSHAKE_FAILED", id),
            Err(e) => e,
        };
        self.report_exit(id, failure.code)?;
        Err(failure)
    }
    fn stop(&mut self, id: &str) -> Result<()> {
        let Some(child) = self.children.get_mut(id) else {
            return Err(error("PLUGIN_EXIT", id));
        };
        let result = child
            .rpc(Json.encode(&obj! {"wire"=>1,"op"=>"stop"}), 1000)
            .and_then(|r| parse(&r));
        let success = result
            .as_ref()
            .is_ok_and(|v| *v == obj! {"wire"=>1,"op"=>"stopped"});
        self.report_exit(id, if success { "SHUTDOWN" } else { "STOP_FAILED" })?;
        if success {
            Ok(())
        } else {
            Err(error("STOP_FAILED", id))
        }
    }
    fn dispatch(&mut self, id: &str, msg: &Value, timeout: i64) -> Result<Value> {
        let child = self
            .children
            .get_mut(id)
            .ok_or_else(|| error("PLUGIN_EXIT", id))?;
        let raw = Json.encode(msg);
        if raw.len() > WIRE_LIMIT {
            return Err(error("FRAME_LIMIT", "outbound"));
        }
        self.dispatches += 1;
        emit(
            &obj! {"kind"=>"dispatch","request"=>&msg["request"],"instance"=>id,
            "ordinal"=>self.dispatches,"pid"=>i64::from(child.pid),"command"=>&msg["command"]},
        )?;
        let result = child.rpc(raw, timeout).and_then(|bytes| parse(&bytes));
        match result {
            Ok(value) => {
                emit(
                    &obj! {"kind"=>"returned","request"=>&msg["request"],"instance"=>id,
                    "op"=>match value["op"].text(){"stage"=>"stage","error"=>"error","child"=>"child",_=>"invalid"},
                    "result_hash"=>Json.digest(&value["patch"])},
                )?;
                Ok(value)
            }
            Err(e) => {
                self.report_exit(id, e.code)?;
                Err(e)
            }
        }
    }
    fn barrier(&mut self, point: &str, context: &Value) -> Result<()> {
        if self.gate.as_deref() == Some(point) {
            emit(&obj! {"kind"=>"barrier","at"=>point,"context"=>context})?;
            self.gate = None;
            let bytes = line()?.ok_or_else(|| error("INTERRUPTED", "controller gone"))?;
            if bytes != b"go\n" && bytes != b"go\r\n" {
                return Err(error("INTERRUPTED", "barrier held"));
            }
        }
        Ok(())
    }
    fn observe(&mut self, observation: Value) -> Result<()> {
        emit(&observation)
    }
}
