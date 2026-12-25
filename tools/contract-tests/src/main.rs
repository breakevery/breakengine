//! Explicitly selected test host. The production CLI never links this package.
use breakengine_cli::{
    adapter::{Adapter, Windows, emit},
    entry::{Args, Driver, execute, finish},
    store::{Store, now},
};
use breakengine_core::runtime::Policy;
use host_api::{Journal, Platform, Position, Result, Value, Write, error, obj};

struct Memory {
    records: Vec<Value>,
    authority: Value,
}
impl Memory {
    fn load(source: Store) -> Result<Self> {
        Ok(Self {
            records: source.after(0)?,
            authority: source.authority()?,
        })
    }
}
impl Journal for Memory {
    fn tip(&self) -> Result<(i64, String, i64)> {
        let row = self
            .records
            .last()
            .ok_or_else(|| error("BROKEN_CHAIN", "test snapshot"))?;
        Ok((
            self.records.len() as i64,
            row["hash"].string()?.into(),
            row["body"]["version"].int()?,
        ))
    }
    fn after(&self, seq: i64) -> Result<Vec<Value>> {
        self.records
            .get(seq as usize..)
            .map(|rows| rows.to_vec())
            .ok_or_else(|| error("TAIL_CONFLICT", "test index"))
    }
    fn authority(&self) -> Result<Value> {
        Ok(self.authority.clone())
    }
    fn persist(&mut self, r: &Value, w: Write) -> Result<Position> {
        let (seq, hash, version) = self.tip()?;
        let b = &r["body"];
        if b["seq"].int() != Ok(seq + 1) || b["prev"].text() != hash {
            return Err(error("TAIL_CONFLICT", "test journal"));
        }
        match w {
            Write::Protected(g) => {
                if !self.authority["enabled"].flag()
                    || self.authority["ref"].text() != g.approval
                    || self.authority["epoch"].int() != Ok(g.epoch)
                    || version != g.version
                    || now() >= g.expires
                {
                    return Err(error("AUTH_CHANGED", "test fence"));
                }
            }
            Write::Authority { previous, next } => {
                if previous != self.authority["epoch"].int().unwrap_or(0) {
                    return Err(error("AUTH_CHANGED", "test decision"));
                }
                self.authority = next;
            }
            Write::Append => {}
        }
        let position = Position {
            seq: seq + 1,
            hash: r["hash"].string()?.into(),
        };
        self.records.push(r.clone());
        Ok(position)
    }
}

struct Injected {
    backend: Box<dyn Journal>,
    fault: String,
    memory: bool,
}
impl Journal for Injected {
    fn tip(&self) -> Result<(i64, String, i64)> {
        self.backend.tip()
    }
    fn after(&self, n: i64) -> Result<Vec<Value>> {
        self.backend.after(n)
    }
    fn authority(&self) -> Result<Value> {
        self.backend.authority()
    }
    fn persist(&mut self, r: &Value, w: Write) -> Result<Position> {
        let b = &r["body"];
        let phase = b["phase"].text();
        if self.fault.eq_ignore_ascii_case(phase) {
            emit(&obj! {"kind"=>"injection","at"=>phase,"confirmed"=>false,"seq"=>&b["seq"]})?;
            return Err(error("AUDIT_UNAVAILABLE", format!("before {phase}")));
        }
        let saved = self.backend.persist(r, w)?;
        if self.memory {
            emit(&obj! {"kind"=>"memory_record","record"=>r})?;
        }
        if self.fault == "confirm" && phase == "COMMIT" {
            emit(&obj! {"kind"=>"injection","at"=>"confirm","confirmed"=>false,"seq"=>saved.seq})?;
            return Err(error("AUDIT_UNAVAILABLE", "lost local acknowledgement"));
        }
        Ok(saved)
    }
}

struct Substitute {
    real: Windows,
    memory: bool,
    simulated_target: std::collections::BTreeMap<String, Value>,
}
impl Platform for Substitute {
    fn host_name(&self) -> &'static str {
        if self.memory { "memory-cli" } else { "lab-cli" }
    }
    fn now_ms(&self) -> i64 {
        self.real.now_ms()
    }
    fn monotonic_ms(&self) -> i64 {
        self.real.monotonic_ms()
    }
    fn artifact(&self, id: &str) -> Result<String> {
        self.real.artifact(id)
    }
    fn start(&mut self, b: &Value) -> Result<()> {
        self.real.start(b)
    }
    fn stop(&mut self, id: &str) -> Result<()> {
        self.real.stop(id)
    }
    fn dispatch(&mut self, id: &str, msg: &Value, limit: i64) -> Result<Value> {
        let result = self.real.dispatch(id, msg, limit)?;
        if id == "test.external" {
            // Deliberately outside the transaction. The controller observes an
            // accepted effect, while the recovering host has no target receipt.
            let operation = format!("sim-{}", msg["request"].string()?);
            if self
                .simulated_target
                .insert(operation.clone(), msg["args"].clone())
                .is_some()
            {
                return Err(error("DOUBLE_SUBMISSION", "simulator"));
            }
            emit(
                &obj! {"kind"=>"simulated-target","effect"=>operation,"request"=>&msg["request"],
                "stored"=>self.simulated_target.len() as i64,"acknowledgement"=>"withheld"},
            )?;
        }
        Ok(result)
    }
    fn barrier(&mut self, point: &str, context: &Value) -> Result<()> {
        self.real.barrier(point, context)
    }
    fn observe(&mut self, v: Value) -> Result<()> {
        self.real.observe(v)
    }
}
struct Lab {
    fault: String,
    memory: bool,
    case: String,
}
impl Driver for Lab {
    type Storage = Injected;
    type Runner = Substitute;
    const LAB: bool = true;
    fn configure(
        self,
        db: Store,
        real: Windows,
        p: &mut Policy,
    ) -> Result<Adapter<Injected, Substitute>> {
        match self.case.as_str() {
            "policy" => p.allowed = Vec::new().into(),
            "ceiling" => p.ceiling = Vec::new().into(),
            "calls" => p.max_calls = 1,
            "bytes" => p.max_bytes = 1,
            "time" => p.max_ms = 0,
            "no-read" => p.read = false,
            "no-events" => p.notifications = false,
            "normal" => {}
            _ => return Err(error("USAGE", "unknown test case")),
        }
        let memory = self.memory;
        let backend: Box<dyn Journal> = if memory {
            Box::new(Memory::load(db)?)
        } else {
            Box::new(db)
        };
        Ok(Adapter {
            journal: Injected {
                backend,
                memory,
                fault: self.fault,
            },
            platform: Substitute {
                real,
                memory,
                simulated_target: Default::default(),
            },
        })
    }
}

fn main() {
    finish(Args::parse().and_then(|mut args| {
        let fault = args.opts.remove("--fault").unwrap_or_default();
        let case = args
            .opts
            .remove("--case")
            .unwrap_or_else(|| "normal".into());
        let memory = match args.opts.remove("--storage").as_deref() {
            Some("memory") => true,
            Some("sqlite") | None => false,
            _ => return Err(error("USAGE", "unknown test storage")),
        };
        if !matches!(
            fault.as_str(),
            "" | "open" | "accept" | "intent" | "commit" | "confirm"
        ) || ((memory || !fault.is_empty()) && args.action != "run")
        {
            return Err(error("USAGE", "test selection"));
        }
        execute(
            args,
            Lab {
                fault,
                memory,
                case,
            },
        )
    }));
}
