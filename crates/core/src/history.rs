//! Replay the complete journal. No cached projection is trusted at startup.
use crate::audit::{FORMAT, NORMAL, first_body};
use host_api::{Codec, Journal, Result, Value, error, obj};
use std::collections::{BTreeMap, BTreeSet};

pub const TERMINALS: [&str; 6] = ["COMMIT", "DENY", "FAIL", "REPLAY", "ABORT", "REVIEW"];

#[derive(Default)]
pub struct History {
    pub records: Vec<Value>,
    pub state: Value,
    pub version: i64,
    pub authority: Value,
    pub project: String,
    pub pending: BTreeMap<String, Value>,
    pub keys: BTreeMap<String, Value>,
    pub events: Vec<Value>,
    pub delivered: BTreeSet<String>,
    pub subscribed: bool,
    pub active_session: Option<String>,
    pub ready: bool,
}

pub fn key_for(b: &Value) -> String {
    format!(
        "{}\n{}\n{}\n{}",
        b["project"].text(),
        b["actor"].text(),
        b["command"].text(),
        b["input"]["key"].text()
    )
}

pub fn receipt(b: &Value) -> Value {
    let replay = b["phase"].text() == "REPLAY";
    obj! {
        "kind"=>"receipt","request"=>&b["request"], "root"=>&b["root"],"parent"=>&b["parent"],
        "status"=>&b["status"],"phase"=>&b["phase"],"version"=>&b["version"],
        "audit_ref"=>&b["seq"],"commit_ref"=>if replay{b["origin"].clone()}else if b["phase"].text()=="COMMIT" {b["seq"].clone()}else{Value::Null},
        "original_request"=>&b["detail"]["original_request"],
        "result_version"=>if replay {b["detail"]["original_version"].clone()} else {b["version"].clone()},
        "result"=>&b["output"]
    }
}

impl History {
    pub fn seq(&self) -> i64 {
        self.records.len() as i64
    }
    pub fn last_hash(&self) -> String {
        self.records
            .last()
            .map(|r| r["hash"].text().to_owned())
            .unwrap_or_else(|| "0".repeat(64))
    }
    pub fn body(&self, seq: i64) -> &Value {
        if seq < 1 {
            return &Value::Null;
        }
        self.records
            .get((seq - 1) as usize)
            .map(|r| &r["body"])
            .unwrap_or(&Value::Null)
    }
    pub fn checkpoint(&self) -> Value {
        obj! {"project"=>&self.project,"segment"=>1,"seq"=>self.seq(),"hash"=>self.last_hash()}
    }
    pub fn snapshot(&self) -> Value {
        obj! {"kind"=>"snapshot","version"=>self.version,"state"=>&self.state,
        "event_count"=>self.events.len() as i64, "delivered"=>self.delivered.len() as i64,
        "pending"=>self.pending.keys().map(Value::from).collect::<Vec<_>>(),
        "review"=>self.keys.values().filter(|b|b["phase"].text()=="REVIEW").map(|b|b["request"].clone()).collect::<Vec<_>>(),
        "tip"=>self.checkpoint()}
    }
    pub fn receipts(&self) -> Vec<Value> {
        self.records
            .iter()
            .map(|r| &r["body"])
            .filter(|b| TERMINALS.contains(&b["phase"].text()))
            .map(receipt)
            .collect()
    }
    pub fn load(host: &(impl Journal + Codec), checkpoint: Option<&Value>) -> Result<Self> {
        let mut history = Self::default();
        history.refresh(host)?;
        if history.records.is_empty() {
            return Err(error("BROKEN_CHAIN", "missing INIT"));
        }
        if let Some(anchor) = checkpoint {
            let index = anchor["seq"].int().unwrap_or_default();
            if !anchor.has_exact(&["project", "segment", "seq", "hash"])
                || anchor["project"].text() != history.project
                || anchor["segment"].int() != Ok(1)
                || index < 1
                || index > history.seq()
                || history.records[(index - 1) as usize]["hash"] != anchor["hash"]
            {
                return Err(error("CHECKPOINT_CONFLICT", format!("record {index}")));
            }
        }
        Ok(history)
    }
    pub fn refresh(&mut self, host: &(impl Journal + Codec)) -> Result<()> {
        for row in host.after(self.seq())? {
            self.apply(row, host)?;
        }
        if host.tip()? != (self.seq(), self.last_hash(), self.version) {
            return Err(error("TAIL_CONFLICT", format!("record {}", self.seq())));
        }
        if host.authority()? != self.authority {
            return Err(error("AUTHORITY_CONFLICT", "journal mismatch"));
        }
        Ok(())
    }
    pub fn apply(&mut self, row: Value, codec: &impl Codec) -> Result<()> {
        let seq = self.seq() + 1;
        let broken = |reason: &str| error("BROKEN_CHAIN", format!("record {seq} {reason}"));
        let b = &row["body"];
        let template = first_body("", "", 0, 0, &Value::Null, codec);
        if !row.has_exact(&["body", "hash"])
            || !b
                .map()
                .is_ok_and(|m| m.keys().eq(template.map().unwrap().keys()))
            || b["format"].text() != FORMAT
            || b["algorithm"].text() != "sha256"
            || b["segment"].int() != Ok(1)
            || b["policy"].text() != NORMAL
            || b["seq"].int() != Ok(seq)
            || b["prev"].text() != self.last_hash()
            || row["hash"].text() != codec.digest(b)
            || b["project"].text().is_empty()
            || b["state_hash"].text() != codec.digest(&b["state"])
        {
            return Err(broken("encoding or digest"));
        }
        let phase = b["phase"].text();
        let id = b["request"].text();
        let ver = b["version"].int().map_err(|_| broken("version"))?;
        if seq == 1 {
            if phase != "INIT" || b["state"].map().is_err() || ver < 0 {
                return Err(broken("init"));
            }
            self.project = b["project"].text().into();
        } else if b["project"].text() != self.project
            || (phase != "COMMIT" && (ver != self.version || b["state"] != self.state))
        {
            return Err(broken("unexpected state"));
        }
        for (field, hash) in [("input", "input_hash"), ("output", "output_hash")] {
            let redacted = field == "input" && b["detail"]["redacted"].flag();
            if redacted && b[field].is_null() && crate::plan::hex_hash(&b[hash]) {
                continue;
            }
            if (b[field].is_null() && !b[hash].is_null())
                || (!b[field].is_null() && codec.digest(&b[field]) != b[hash].text())
            {
                return Err(broken("content hash"));
            }
        }
        if !id.is_empty() && phase != "ACCEPT" {
            let prev = self
                .pending
                .get(id)
                .ok_or_else(|| broken("request not pending"))?;
            if [
                "root",
                "parent",
                "command",
                "actor",
                "provider",
                "artifact",
                "input_hash",
                "scope",
                "plan",
                "effect",
            ]
            .iter()
            .any(|k| prev[k] != b[k])
            {
                return Err(broken("request binding"));
            }
            let intended = prev["phase"].text() == "INTENT";
            match phase {
                "DENY" | "REPLAY" | "INTENT" if !intended => {}
                "FAIL" | "COMMIT" if intended => {}
                "ABORT" if !intended || b["effect"].is_null() => {}
                "REVIEW" if intended && !b["effect"].is_null() => {}
                _ => return Err(broken("illegal request transition")),
            }
        }
        if (phase == "INTENT" || TERMINALS.contains(&phase)) && id.is_empty() {
            return Err(broken("missing request"));
        }
        match phase {
            "INIT" if seq == 1 => {}
            "GRANT" | "REVOKE" => {
                let next = &b["detail"]["grant"];
                if b["actor"].text() != "deployment-owner"
                    || next["epoch"].int() != Ok(self.authority["epoch"].int().unwrap_or(0) + 1)
                    || next["enabled"].flag() != (phase == "GRANT")
                    || next["project"].text() != self.project
                {
                    return Err(broken("authority transition"));
                }
                self.authority = next.clone();
            }
            "OPEN" if self.active_session.is_none() && self.pending.is_empty() => {
                self.active_session = Some(b["session"].string()?.into());
                self.ready = false;
            }
            "READY" if self.active_session.is_some() && !self.ready => self.ready = true,
            "CLOSE" | "SESSION_ABORT"
                if self.active_session.is_some() && self.pending.is_empty() =>
            {
                self.active_session = None;
                self.ready = false;
                self.subscribed = false;
            }
            "LOAD_INTENT" | "ACTIVATE" | "DEGRADE" | "LOAD_FAIL" | "ROLLBACK" | "STOP"
            | "BOOT_DENY" | "TRANSPORT"
                if self.active_session.is_some() => {}
            "ADMIN_DENY" => {}
            "ACCEPT" if self.ready && !id.is_empty() && id == format!("q{seq}") => {
                self.pending.insert(id.into(), b.clone());
            }
            "INTENT" => {
                if self.keys.contains_key(&key_for(b)) {
                    return Err(broken("duplicate intent"));
                }
                self.pending.insert(id.into(), b.clone());
            }
            "COMMIT" => {
                if ver != self.version + 1
                    || b["input"]["expected_version"].int() != Ok(self.version)
                    || self.keys.contains_key(&key_for(b))
                    || b["status"].text() != "OK"
                    || b["event"]["id"].text() != format!("e{seq}")
                    || b["event"]["request"] != b["request"]
                    || !self.authority["enabled"].flag()
                    || b["epoch"] != self.authority["epoch"]
                    || b["approval"] != self.authority["ref"]
                {
                    return Err(broken("commit"));
                }
                let mut next = self.state.clone();
                for (k, v) in b["output"].map().map_err(|_| broken("output"))? {
                    if next[k].is_null() || b["input"]["args"][k] != *v {
                        return Err(broken("output mismatch"));
                    }
                    next.put(k, v);
                }
                if next != b["state"] {
                    return Err(broken("projection"));
                }
                self.keys.insert(key_for(b), b.clone());
                self.events.push(b["event"].clone());
            }
            "REVIEW" => {
                self.keys.insert(key_for(b), b.clone());
            }
            "REPLAY" => {
                let prior = self
                    .keys
                    .get(&key_for(b))
                    .ok_or_else(|| broken("no original"))?;
                if prior["phase"].text() != "COMMIT"
                    || prior["seq"] != b["origin"]
                    || prior["input_hash"] != b["input_hash"]
                    || prior["output"] != b["output"]
                {
                    return Err(broken("original result"));
                }
            }
            "FAIL" | "DENY" | "ABORT" => {}
            "SUBSCRIBE" => self.subscribed = true,
            "UNSUBSCRIBE" => self.subscribed = false,
            "DELIVER" | "DUPLICATE" => {
                if !self.subscribed
                    || !self.events.contains(&b["event"])
                    || self.delivered.insert(b["event"]["id"].text().into()) != (phase == "DELIVER")
                {
                    return Err(broken("event delivery"));
                }
            }
            "DELIVERY_DENY" | "SUBSCRIBE_DENY" => {}
            _ => return Err(broken("unknown or misplaced phase")),
        }
        if TERMINALS.contains(&phase) {
            self.pending.remove(id);
        }
        self.state = b["state"].clone();
        self.version = ver;
        self.records.push(row);
        Ok(())
    }
}
