//! Deployment administration and the restricted JSON-lines front end have
//! separate entry points. No grant is parsed from a business message.
use crate::{
    adapter::{Adapter, Windows, emit, line},
    codec::{Json, parse},
    sandbox,
    store::Store,
};
use breakengine_core::{
    audit::first_d1,
    history::History,
    plan::Plan,
    runtime::{Policy, Runtime, create},
};
use host_api::{Codec, Journal, Platform, Result, Value, error, obj};
use std::{
    collections::BTreeMap,
    env,
    fs::{self, File, OpenOptions},
    io::Write,
    os::windows::fs::OpenOptionsExt,
    path::{Path, PathBuf},
};

pub trait Driver {
    type Storage: Journal;
    type Runner: Platform;
    const LAB: bool;
    fn configure(
        self,
        db: Store,
        windows: Windows,
        policy: &mut Policy,
    ) -> Result<Adapter<Self::Storage, Self::Runner>>;
}
pub struct Production;
impl Driver for Production {
    type Storage = Store;
    type Runner = Windows;
    const LAB: bool = false;
    fn configure(
        self,
        db: Store,
        windows: Windows,
        _: &mut Policy,
    ) -> Result<Adapter<Store, Windows>> {
        Ok(Adapter {
            journal: db,
            platform: windows,
        })
    }
}

pub struct Args {
    pub action: String,
    pub opts: BTreeMap<String, String>,
}
impl Args {
    pub fn parse() -> Result<Self> {
        let mut args = env::args().skip(1);
        let action = args
            .next()
            .ok_or_else(|| error("USAGE", "missing action"))?;
        let mut opts = BTreeMap::new();
        while let Some(key) = args.next() {
            let value = args
                .next()
                .ok_or_else(|| error("USAGE", "missing option value"))?;
            if !key.starts_with("--")
                || value.starts_with("--")
                || opts.insert(key, value).is_some()
            {
                return Err(error("USAGE", "invalid or repeated option"));
            }
        }
        Ok(Self { action, opts })
    }
    pub fn get(&self, key: &str) -> Option<&str> {
        self.opts.get(key).map(String::as_str)
    }
    pub fn need(&self, key: &'static str) -> Result<&str> {
        self.get(key).ok_or_else(|| error("USAGE", key))
    }
}

fn read(path: &Path) -> Result<Value> {
    if !fs::metadata(path).is_ok_and(|m| m.is_file() && m.len() <= 262144) {
        return Err(error("INVALID_FILE", "bounded JSON input required"));
    }
    parse(&fs::read(path).map_err(|_| error("INVALID_FILE", "read"))?)
}
fn put(path: &Path, raw: &[u8]) -> Result<()> {
    let mut file =
        File::create_new(path).map_err(|_| error("EXPORT_FAILED", "new file required"))?;
    file.write_all(raw)
        .and_then(|_| file.sync_all())
        .map_err(|_| error("EXPORT_FAILED", "write"))
}
fn lines(values: impl IntoIterator<Item = Value>) -> Vec<u8> {
    let mut stream = vec![];
    for v in values {
        stream.extend(Json.encode(&v));
        stream.push(b'\n');
    }
    stream
}
fn bundle(dir: &Path, h: &History, manifest: &Value) -> Result<()> {
    fs::create_dir(dir).map_err(|_| error("EXPORT_FAILED", "new bundle required"))?;
    put(&dir.join("chain.jsonl"), &lines(h.records.clone()))?;
    let init = h.body(1);
    put(
        &dir.join("initial.json"),
        &Json.encode(&obj! {"version"=>&init["version"],"state"=>&init["state"]}),
    )?;
    put(&dir.join("state.json"), &Json.encode(&h.snapshot()))?;
    put(&dir.join("receipts.jsonl"), &lines(h.receipts()))?;
    put(&dir.join("events.jsonl"), &lines(h.events.clone()))?;
    put(
        &dir.join("lock.json"),
        &Json.encode(&init["detail"]["lock"]),
    )?;
    put(&dir.join("manifest.json"), &Json.encode(manifest))?;
    Ok(())
}
fn exclusive(path: &Path) -> Result<File> {
    OpenOptions::new()
        .read(true)
        .write(true)
        .share_mode(0)
        .open(path.join("writer.lease"))
        .map_err(|_| error("PROJECT_BUSY", "exclusive business owner"))
}

fn project_dir(path: &Path, init: bool) -> Result<PathBuf> {
    let bad = || {
        error(
            "TEST_PROJECT_REQUIRED",
            "new be-test-* directory under temporary root",
        )
    };
    let temp = env::temp_dir().canonicalize().map_err(|_| bad())?;
    if !path.file_name().and_then(|s| s.to_str()).is_some_and(|s| {
        s.starts_with("be-test-")
            && s.len() <= 64
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
    }) {
        return Err(bad());
    }
    let parent = path
        .parent()
        .ok_or_else(bad)?
        .canonicalize()
        .map_err(|_| bad())?;
    if !parent.starts_with(&temp) {
        return Err(bad());
    }
    if init {
        fs::create_dir(path).map_err(|_| error("ALREADY_INITIALIZED", "fresh project required"))?;
    }
    let canonical = path.canonicalize().map_err(|_| bad())?;
    if !canonical.starts_with(&temp) || canonical.parent() != Some(parent.as_path()) {
        return Err(bad());
    }
    Ok(canonical)
}

fn resolve(raw: &Value, windows: &Windows, lab: bool) -> Result<Plan> {
    let mut artifacts = obj!();
    for p in raw["plugins"].list()? {
        let id = p["id"].text();
        if let Ok(hash) = windows.artifact(id) {
            artifacts.put(id, hash);
        }
    }
    let plan = Plan::resolve(raw, &artifacts, "windows-x86_64", &Json)?;
    if !lab
        && (plan.order.len() != 1
            || plan.order[0]["id"].text() != "example.ball"
            || plan.commands.len() != 1
            || !plan.commands.contains_key("scene.ball.set@1")
            || plan
                .commands
                .values()
                .any(|b| b.command["effect"].text() != "local"))
    {
        return Err(error("PLAN_NOT_SUPPORTED", "sample deployment"));
    }
    let original = parse(include_bytes!("../../../plugins/ball/manifest.json"))?;
    if raw["initial"] != original["initial"] || (!lab && raw["plugins"] != original["plugins"]) {
        return Err(error("PLAN_CHANGED", "test baseline"));
    }
    Ok(plan)
}

fn test_policy() -> Policy {
    let rights = Value::List(vec!["state.write:scene/draft/ball".into()]);
    Policy {
        allowed: rights.clone(),
        ceiling: rights,
        read: true,
        notifications: true,
        max_calls: 6,
        max_depth: 3,
        max_ms: 12000,
        max_bytes: 32768,
    }
}
fn messages<H: host_api::Host>(
    runtime: &mut Runtime<H>,
    delivery: &str,
    follow: Option<&str>,
) -> Result<()> {
    if delivery != "manual" {
        runtime.subscribe()?;
    }
    let mut count = 0;
    loop {
        let raw = match line() {
            Ok(None) => break,
            Ok(Some(bytes)) => bytes,
            Err(e) if e.code == "TRANSPORT_LIMIT" => {
                emit(&runtime.transport_error(e.code)?)?;
                break;
            }
            Err(e) => return Err(e),
        };
        count += 1;
        if count > 64 {
            emit(&runtime.transport_error("SESSION_LIMIT")?)?;
            break;
        }
        let response = match parse(&raw) {
            Ok(input) => {
                if let Some(event_id) = follow {
                    match runtime.continue_event(event_id, &input) {
                        Err(e) if matches!(e.code, "UNKNOWN_EVENT" | "SUBSCRIPTION_DENIED") => {
                            runtime.transport_error(e.code)?
                        }
                        result => result?,
                    }
                } else {
                    runtime.invoke(&input)?
                }
            }
            Err(e) => runtime.transport_error(e.code)?,
        };
        emit(&response)?;
        if !runtime.serving() {
            emit(&obj! {"kind"=>"blocked","reason"=>"REQUIRED_PROVIDER_LOST"})?;
            break;
        }
    }
    if delivery != "manual" {
        for notice in runtime.poll(false)? {
            emit(&notice)?;
        }
        if delivery == "redeliver" {
            for notice in runtime.poll(true)? {
                emit(&notice)?;
            }
        }
    }
    emit(&obj! {"kind"=>"discover","registry"=>runtime.discover()})?;
    runtime.close()?;
    emit(&obj! {"kind"=>"closed","registry"=>runtime.discover()})?;
    emit(&runtime.history().snapshot())
}

pub fn execute<D: Driver>(args: Args, driver: D) -> Result<()> {
    for key in args.opts.keys() {
        if !(matches!(
            key.as_str(),
            "--project"
                | "--plugin"
                | "--manifest"
                | "--audit"
                | "--as"
                | "--plan"
                | "--checkpoint"
                | "--out"
                | "--barrier"
                | "--delivery"
                | "--request"
                | "--ttl-ms"
                | "--follow"
        ) || (D::LAB && key == "--test-plugin"))
        {
            return Err(error("USAGE", "unsupported option"));
        }
    }
    let action = args.action.as_str();
    if action == "vector-d1" {
        return std::io::stdout()
            .lock()
            .write_all(&first_d1(&Json))
            .map_err(|_| error("TRANSPORT_CLOSED", "stdout"));
    }
    if action == "doctor" {
        sandbox::probe()?;
        return emit(
            &obj! {"kind"=>"doctor","target"=>"windows-x86_64","job_available"=>true,
            "sid_derivation"=>true,"launch_verified"=>false,"network_capabilities_requested"=>0},
        );
    }
    if !matches!(
        action,
        "init-test"
            | "plan"
            | "approve-test"
            | "revoke-test"
            | "run"
            | "status"
            | "export"
            | "recover"
    ) {
        return Err(error("USAGE", "unknown action"));
    }
    if args.get("--audit").is_some_and(|s| s != "on") {
        return Err(error("AUDIT_REQUIRED", "audit cannot be disabled"));
    }
    let gate = args.get("--barrier");
    let delivery = args.get("--delivery").unwrap_or("poll");
    if gate.is_some_and(|s| !matches!(s, "accepted" | "intent" | "staged" | "committed"))
        || !matches!(delivery, "manual" | "poll" | "redeliver")
    {
        return Err(error("USAGE", "gate or delivery"));
    }
    let project = project_dir(Path::new(args.need("--project")?), action == "init-test")?;
    let db_path = project.join("audit.sqlite");
    let manifest = project.join("manifest.json");
    let lock = project.join("project.lock.json");
    let plugin = if let Some(path) = args.get("--plugin") {
        PathBuf::from(path)
    } else {
        env::current_exe()
            .map_err(|_| error("MISSING_ARTIFACT", "plugin path"))?
            .with_file_name("ball.exe")
    };
    let mut windows = Windows::new(
        plugin,
        args.get("--test-plugin").map(PathBuf::from),
        gate.map(str::to_string),
    );
    let input = args
        .get("--manifest")
        .map(PathBuf::from)
        .unwrap_or_else(|| manifest.clone());
    if action == "init-test" {
        let raw = if args.get("--manifest").is_some() {
            read(&input)?
        } else {
            parse(include_bytes!("../../../plugins/ball/manifest.json"))?
        };
        let plan = resolve(&raw, &windows, D::LAB)?;
        let db = Store::open(&db_path, true, false)?;
        let project_id = db.unique_id()?;
        let mut host = Adapter {
            journal: db,
            platform: windows,
        };
        create(&mut host, &project_id, &plan)?;
        put(&manifest, &Json.encode(&raw))?;
        put(&lock, &Json.encode(&plan.lock))?;
        put(&project.join("writer.lease"), b"BE1")?;
        return emit(
            &obj! {"kind"=>"created","project"=>project_id,"plan"=>&plan.id,"enabled"=>false},
        );
    }
    if [
        "audit.sqlite",
        "project.lock.json",
        "manifest.json",
        "writer.lease",
    ]
    .iter()
    .any(|rel| fs::symlink_metadata(project.join(rel)).is_ok_and(|m| m.file_type().is_symlink()))
    {
        return Err(error("TEST_PROJECT_REQUIRED", "indirect project path"));
    }
    let checkpoint = args
        .get("--checkpoint")
        .map(|p| read(Path::new(p)))
        .transpose()?;
    let _lease = if matches!(action, "run" | "recover" | "approve-test") {
        Some(exclusive(&project)?)
    } else {
        None
    };
    let diagnostic = matches!(action, "status" | "export" | "plan");
    let db = Store::open(&db_path, false, diagnostic)?;
    let plan = if matches!(action, "run" | "approve-test" | "plan") {
        Some(resolve(&read(&input)?, &windows, D::LAB)?)
    } else {
        None
    };
    if let Some(p) = &plan {
        let manifest_hash = p.lock["manifest_hash"].string()?.to_owned();
        windows.pinned_metadata = vec![
            (input, manifest_hash.clone()),
            (manifest.clone(), manifest_hash),
            (lock.clone(), Json.digest(&p.lock)),
        ];
    }
    let mut policy = test_policy();
    let adapter = driver.configure(db, windows, &mut policy)?;
    let rights = policy.allowed.clone();
    let mut runtime = Runtime::attach(adapter, policy, checkpoint.as_ref())?;
    if &read(&lock)? != runtime.lock() {
        return Err(error("LOCK_CONFLICT", "stored deployment lock"));
    }
    let raw = read(&manifest)?;
    if Json.digest(&raw) != runtime.lock()["manifest_hash"].text() {
        return Err(error("PLAN_CHANGED", "stored manifest"));
    }
    let deployment = || {
        plan.as_ref()
            .ok_or_else(|| error("INVALID_MANIFEST", "missing plan"))
    };
    match action {
        "plan" => {
            let p = deployment()?;
            let difference = p.compare(runtime.lock()).err().map(|e| e.code);
            let approval_error = runtime.check_approval(p).err().map(|e| e.code);
            emit(
                &obj! {"kind"=>"plan","plan"=>&p.id,"lock"=>&p.lock,"plugins"=>p.order.clone(),
                "difference"=>difference,"enabled"=>approval_error.is_none(),"approval_error"=>approval_error,
                "guarantees"=>obj!{"file"=>"staged RX","network_capabilities"=>0,
                "mode"=>"AppContainer","fallback"=>false,"activation_requires_probe"=>true}},
            )
        }
        "approve-test" => {
            let ttl = args
                .get("--ttl-ms")
                .unwrap_or("3600000")
                .parse()
                .map_err(|_| error("USAGE", "ttl"))?;
            let decision = runtime.approve(
                args.need("--as")?,
                deployment()?,
                args.need("--plan")?,
                rights,
                ttl,
            )?;
            emit(&decision)
        }
        "revoke-test" => emit(&runtime.revoke(args.need("--as")?)?),
        "status" => {
            if let Some(id) = args.get("--request") {
                emit(&runtime.lookup(id)?)
            } else {
                emit(&runtime.history().snapshot())
            }
        }
        "export" => {
            bundle(Path::new(args.need("--out")?), runtime.history(), &raw)?;
            emit(&runtime.history().snapshot())
        }
        "recover" => emit(&runtime.recover()?),
        "run" => {
            emit(&runtime.open(deployment()?)?)?;
            messages(&mut runtime, delivery, args.get("--follow"))
        }
        _ => Err(error("USAGE", "unknown action")),
    }
}

pub fn finish(result: Result<()>) {
    if let Err(e) = result {
        let code = match e.code {
            "USAGE" => 2,
            "AUDIT_UNAVAILABLE"
            | "BROKEN_CHAIN"
            | "TAIL_CONFLICT"
            | "CHECKPOINT_CONFLICT"
            | "AUTHORITY_CONFLICT"
            | "RECOVERY_REQUIRED"
            | "LOCK_CONFLICT" => 4,
            "TRANSPORT_CLOSED" | "INTERRUPTED" => 5,
            _ => 3,
        };
        let _ = emit(&obj! {"kind"=>"error","error"=>e.code,"detail"=>e.detail,
        "diagnostic_only"=>code==4 || e.code=="AUDIT_REQUIRED",
        "unobserved_interval"=>if code==4||e.code=="AUDIT_REQUIRED"{Some("unknown")}else{None}});
        std::process::exit(code);
    }
}
