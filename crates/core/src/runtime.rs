//! Session, loading transactions, recovery and the only journal writer.
use crate::{
    audit::{NORMAL, first_body, seal},
    history::{History, receipt},
    plan::{Binding, Plan},
};
use host_api::{Guard, Host, Result, Value, Write, error, obj};
use std::collections::{BTreeMap, BTreeSet};

pub const OPERATOR: &str = "test-operator";
pub const OWNER: &str = "deployment-owner";

#[derive(Clone)]
pub struct Policy {
    pub allowed: Value,
    pub ceiling: Value,
    pub read: bool,
    pub notifications: bool,
    pub max_calls: i64,
    pub max_depth: i64,
    pub max_ms: i64,
    pub max_bytes: i64,
}

pub struct Runtime<H: Host> {
    pub(crate) adapter: H,
    pub(crate) ledger: History,
    pub(crate) session: String,
    pub(crate) registry: BTreeMap<String, Binding>,
    pub(crate) plan_id: String,
    pub(crate) policy: Policy,
    started: Vec<String>,
    serving: bool,
    halted: bool,
}

pub fn create(host: &mut impl Host, project: &str, plan: &Plan) -> Result<()> {
    if host.tip()?.0 != 0 {
        return Err(error("ALREADY_INITIALIZED", "nonempty journal"));
    }
    let body = first_body(
        project,
        host.host_name(),
        host.now_ms(),
        plan.initial["version"].int()?,
        &plan.initial["state"],
        host,
    )
    .with("detail", obj! {"lock"=>&plan.lock});
    let row = seal(body, host);
    let saved = host.persist(&row, Write::Append)?;
    if saved.seq != 1 || saved.hash != row["hash"].text() {
        return Err(error("AUDIT_UNAVAILABLE", "INIT confirmation"));
    }
    Ok(())
}

impl<H: Host> Runtime<H> {
    pub fn attach(host: H, policy: Policy, checkpoint: Option<&Value>) -> Result<Self> {
        let ledger = History::load(&host, checkpoint)?;
        let session = format!("s{}", ledger.seq() + 1);
        let plan_id = ledger.body(1)["detail"]["lock"]["project_plan"]
            .string()?
            .to_owned();
        Ok(Self {
            adapter: host,
            ledger,
            session,
            registry: BTreeMap::new(),
            plan_id,
            policy,
            started: vec![],
            serving: false,
            halted: false,
        })
    }
    pub fn history(&self) -> &History {
        &self.ledger
    }
    pub fn lock(&self) -> &Value {
        &self.ledger.body(1)["detail"]["lock"]
    }
    pub(crate) fn refresh(&mut self) -> Result<()> {
        if self.halted {
            return Err(error("AUDIT_UNAVAILABLE", "admission closed"));
        }
        if let Err(e) = self.ledger.refresh(&self.adapter) {
            self.halted = true;
            return Err(e);
        }
        Ok(())
    }
    pub(crate) fn write(
        &mut self,
        phase: &str,
        status: &str,
        fields: &Value,
        op: Write,
    ) -> Result<Value> {
        if self.halted {
            return Err(error("AUDIT_UNAVAILABLE", "admission closed"));
        }
        let mut b = first_body(
            &self.ledger.project,
            self.adapter.host_name(),
            self.adapter.now_ms(),
            self.ledger.version,
            &self.ledger.state,
            &self.adapter,
        );
        b.put("session", &self.session);
        b.put("actor", OPERATOR);
        b.put("plan", &self.plan_id);
        b.put("approval", &self.ledger.authority["ref"]);
        b.put("epoch", self.ledger.authority["epoch"].int().unwrap_or(0));
        for (k, v) in fields.map()? {
            b.put(k, v);
        }
        for (field, hash) in [
            ("input", "input_hash"),
            ("output", "output_hash"),
            ("state", "state_hash"),
        ] {
            if !b[field].is_null() {
                b.put(hash, self.adapter.digest(&b[field]));
            }
        }
        b.put("seq", self.ledger.seq() + 1);
        b.put("prev", self.ledger.last_hash());
        b.put("phase", phase);
        b.put("status", status);
        let row = seal(b.clone(), &self.adapter);
        let saved = match self.adapter.persist(&row, op) {
            Ok(p) => p,
            Err(e) => {
                if !matches!(e.code, "AUTH_CHANGED" | "VERSION_CONFLICT") {
                    self.halted = true;
                }
                return Err(e);
            }
        };
        if saved.seq != self.ledger.seq() + 1 || saved.hash != row["hash"].text() {
            self.halted = true;
            return Err(error("AUDIT_UNAVAILABLE", "unconfirmed position"));
        }
        if let Err(e) = self.ledger.apply(row, &self.adapter) {
            self.halted = true;
            return Err(e);
        }
        Ok(b)
    }
    pub(crate) fn append(&mut self, phase: &str, status: &str, fields: &Value) -> Result<Value> {
        self.write(phase, status, fields, Write::Append)
    }
    fn refuse_admin(&mut self, who: &str, code: &'static str) -> Result<Value> {
        let source = if who == OWNER { OWNER } else { "untrusted" };
        self.append("ADMIN_DENY", code, &obj! {"actor"=>source})?;
        Err(error(code, "deployment decision"))
    }

    /// Called only by the deployment adapter, never exposed on the request bus.
    pub fn approve(
        &mut self,
        who: &str,
        plan: &Plan,
        requested: &str,
        rights: Value,
        ttl: i64,
    ) -> Result<Value> {
        self.refresh()?;
        if who != OWNER {
            return self.refuse_admin(who, "ROOT_REQUIRED");
        }
        if self.ledger.active_session.is_some() || !self.ledger.pending.is_empty() {
            return self.refuse_admin(who, "RECOVERY_REQUIRED");
        }
        if plan.id != requested || plan.compare(self.lock()).is_err() {
            return self.refuse_admin(who, "PLAN_CHANGED");
        }
        if !(1..=3_600_000).contains(&ttl)
            || !rights
                .list()?
                .iter()
                .all(|r| self.policy.allowed.contains(r.text()))
        {
            return self.refuse_admin(who, "SCOPE_DENIED");
        }
        let previous = self.ledger.authority["epoch"].int().unwrap_or(0);
        let now = self.adapter.now_ms();
        let mut grant = obj! {"epoch"=>previous+1, "project"=>&self.ledger.project,"issuer"=>OWNER,
        "subject"=>OPERATOR,"policy"=>NORMAL,"plan"=>&plan.id,"artifacts"=>&plan.lock["artifacts"],
        "commands"=>plan.commands.keys().map(Value::from).collect::<Vec<_>>(),
        "rights"=>rights, "enabled"=>true,"read"=>self.policy.read,"subscribe"=>self.policy.notifications,
        "issued"=>now,"expires"=>now+ttl};
        grant.put("ref", self.adapter.digest(&grant));
        self.authority_record("GRANT", grant, previous)
    }
    pub fn revoke(&mut self, who: &str) -> Result<Value> {
        self.refresh()?;
        if who != OWNER {
            return self.refuse_admin(who, "ROOT_REQUIRED");
        }
        if self.ledger.authority.is_null() {
            return self.refuse_admin(who, "NO_APPROVAL");
        }
        let previous = self.ledger.authority["epoch"].int()?;
        let next = self
            .ledger
            .authority
            .clone()
            .with("enabled", false)
            .with("epoch", previous + 1);
        self.authority_record("REVOKE", next, previous)
    }
    fn authority_record(&mut self, phase: &str, next: Value, previous: i64) -> Result<Value> {
        let fields = obj! {"actor"=>OWNER,"epoch"=>previous+1,"approval"=>&next["ref"],"detail"=>obj!{"grant"=>&next}};
        let body = self.write(
            phase,
            "OK",
            &fields,
            Write::Authority {
                previous,
                next: next.clone(),
            },
        )?;
        Ok(obj! {"kind"=>"authority","authority"=>next,"audit_ref"=>&body["seq"]})
    }
    pub(crate) fn guard(&self) -> Result<Guard> {
        let a = self.adapter.authority()?;
        if a.is_null() {
            return Err(error("NO_APPROVAL", "empty grant"));
        }
        if !a["enabled"].flag() {
            return Err(error("REVOKED", "disabled grant"));
        }
        if a != self.ledger.authority
            || a["project"].text() != self.ledger.project
            || a["issuer"].text() != OWNER
            || a["subject"].text() != OPERATOR
            || a["policy"].text() != NORMAL
            || a["plan"].text() != self.plan_id
            || a["artifacts"] != self.lock()["artifacts"]
        {
            return Err(error("AUTH_CHANGED", "grant binding"));
        }
        let now = self.adapter.now_ms();
        if now < a["issued"].int()? || now >= a["expires"].int()? {
            return Err(error("EXPIRED", "grant lifetime"));
        }
        Ok(Guard {
            epoch: a["epoch"].int()?,
            approval: a["ref"].string()?.to_owned(),
            expires: a["expires"].int()?,
            version: self.ledger.version,
        })
    }
    /// A preflight describes the current grant. It never starts a provider.
    pub fn check_approval(&self, plan: &Plan) -> Result<()> {
        plan.compare(self.lock())?;
        self.guard().map(|_| ())
    }
    /// Lookup is a read of the original command result. Re-check live rights
    /// here as well as on idempotent retries. Diagnostics stay administrative.
    pub fn lookup(&mut self, id: &str) -> Result<Value> {
        self.refresh()?;
        let denied = || error("READ_DENIED", "request lookup");
        let grant = &self.ledger.authority;
        if !self.policy.read || !grant["read"].flag() || self.guard().is_err() {
            return Err(denied());
        }
        let body = self
            .ledger
            .records
            .iter()
            .rev()
            .map(|row| &row["body"])
            .find(|b| {
                b["request"].text() == id && crate::history::TERMINALS.contains(&b["phase"].text())
            })
            .ok_or_else(|| error("NOT_FOUND", "request"))?;
        let right = format!("state.write:{}", body["scope"].text());
        if body["actor"].text() != OPERATOR
            || body["plan"].text() != self.plan_id
            || !grant["commands"].contains(body["command"].text())
            || !grant["rights"].contains(&right)
            || !self.policy.allowed.contains(&right)
            || !self.policy.ceiling.contains(&right)
        {
            return Err(denied());
        }
        Ok(receipt(body))
    }
    pub fn discover(&self) -> Vec<Value> {
        if self.guard().is_err() {
            return vec![];
        }
        self.registry
            .iter()
            .filter(|(cmd, b)| {
                self.ledger.authority["commands"].contains(cmd)
                    && self.policy.allowed.list().is_ok_and(|l| {
                        l.iter().any(|r| {
                            r.text()
                                .starts_with(&format!("{}:", b.command["action"].text()))
                                && self.policy.ceiling.contains(r.text())
                                && self.ledger.authority["rights"].contains(r.text())
                                && b.provider["permissions"].contains(r.text())
                        })
                    })
            })
            .map(|(name, _)| Value::from(name))
            .collect()
    }
    pub fn open(&mut self, plan: &Plan) -> Result<Value> {
        self.refresh()?;
        if self.ledger.active_session.is_some() || !self.ledger.pending.is_empty() {
            return Err(error("RECOVERY_REQUIRED", "unclean session"));
        }
        self.session = format!("s{}", self.ledger.seq() + 1);
        self.append(
            "OPEN",
            "OK",
            &obj! {"detail"=>obj!{"offline"=>true,"frontend"=>"cli",
            "limits"=>obj!{"allowed"=>&self.policy.allowed,"ceiling"=>&self.policy.ceiling,
                "read"=>self.policy.read,"notifications"=>self.policy.notifications,
                "calls"=>self.policy.max_calls,"depth"=>self.policy.max_depth,
                "bytes"=>self.policy.max_bytes,"ms"=>self.policy.max_ms}}},
        )?;
        if let Err(e) = plan.compare(self.lock()).and_then(|_| self.guard()) {
            self.append("BOOT_DENY", e.code, &obj!())?;
            self.close()?;
            return Err(e);
        }
        let mut available = BTreeSet::new();
        let mut degraded = vec![];
        for p in &plan.order {
            let id = p["id"].string()?;
            let mut fields = obj! {"provider"=>id,"artifact"=>&p["artifact"],"plugin_version"=>&p["version"],
            "command"=>"kernel.load@1","schema"=>"loader@1","detail"=>obj!{"required"=>&p["required"]}};
            self.append("LOAD_INTENT", "OK", &fields)?;
            let res = if !p["requires"]
                .list()?
                .iter()
                .all(|v| available.contains(v.text()))
            {
                Err(error("DEPENDENCY_UNAVAILABLE", id))
            } else {
                self.guard()
                    .and_then(|_| self.adapter.artifact(id))
                    .and_then(|actual| {
                        if actual != p["artifact"].text() {
                            return Err(error("ARTIFACT_CHANGED", id));
                        }
                        self.adapter.start(p)
                    })
            };
            if let Err(e) = res {
                fields.put(
                    "detail",
                    obj! {"instance"=>id,"cause"=>e.code,"required"=>&p["required"]},
                );
                if p["required"].flag() {
                    self.append("LOAD_FAIL", e.code, &fields)?;
                    self.stop_all()?;
                    self.append(
                        "ROLLBACK",
                        "REQUIRED_FAILED",
                        &obj! {"detail"=>obj!{"registry"=>self.discover()}},
                    )?;
                    self.close()?;
                    return Err(error(e.code, format!("{id} {}", e.detail)));
                }
                self.append("DEGRADE", e.code, &fields)?;
                degraded.push(obj! {"id"=>id,"error"=>e.code});
            } else {
                self.started.push(id.to_owned());
                self.append("ACTIVATE", "OK", &fields)?;
                available.insert(id.to_owned());
            }
        }
        self.refresh()?;
        let guard = self.guard()?;
        let staged = plan
            .commands
            .iter()
            .filter(|(_, b)| available.contains(b.provider["id"].text()))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect();
        self.write(
            "READY",
            "OK",
            &obj! {"detail"=>obj!{"degraded"=>&Value::List(degraded.clone())}},
            Write::Protected(guard),
        )?;
        self.registry = staged;
        self.serving = true;
        Ok(
            obj! {"kind"=>"ready","session"=>&self.session,"registry"=>self.discover(),"degraded"=>degraded},
        )
    }
    pub fn serving(&self) -> bool {
        self.serving && !self.halted
    }

    pub(crate) fn retire(&mut self, id: &str, cause: &str) -> Result<()> {
        let mut failed = BTreeSet::from([id.to_owned()]);
        // Resolve transitive dependents before removing any binding.
        loop {
            let size = failed.len();
            for binding in self.registry.values() {
                if binding.provider["requires"]
                    .list()?
                    .iter()
                    .any(|d| failed.contains(d.text()))
                {
                    failed.insert(binding.provider["id"].string()?.into());
                }
            }
            if failed.len() == size {
                break;
            }
        }
        let required = self
            .registry
            .values()
            .any(|b| failed.contains(b.provider["id"].text()) && b.provider["required"].flag());
        self.registry
            .retain(|_, b| !failed.contains(b.provider["id"].text()));
        for provider in self
            .started
            .clone()
            .into_iter()
            .rev()
            .filter(|p| failed.contains(p))
        {
            if provider != id {
                self.adapter.stop(&provider)?;
            }
            self.started.retain(|p| p != &provider);
            self.append(
                "STOP",
                cause,
                &obj! {"provider"=>&provider,
                "detail"=>obj!{"source"=>id,"required"=>required,"registry"=>self.discover()}},
            )?;
        }
        if required {
            self.stop_all()?;
        }
        Ok(())
    }

    fn stop_all(&mut self) -> Result<()> {
        self.serving = false;
        self.registry.clear();
        while let Some(id) = self.started.pop() {
            let result = self.adapter.stop(&id);
            let code = result.as_ref().err().map_or("OK", |e| e.code);
            self.append("STOP", code, &obj! {"provider"=>id})?;
        }
        Ok(())
    }
    pub fn close(&mut self) -> Result<()> {
        self.refresh()?;
        self.stop_all()?;
        if self.ledger.subscribed {
            self.unsubscribe()?;
        }
        self.append("CLOSE", "OK", &obj!())?;
        Ok(())
    }
    pub fn recover(&mut self) -> Result<Value> {
        self.refresh()?;
        let before = self.ledger.checkpoint();
        let mut resolved = vec![];
        // Resolve children first. Interrupted parents still carry the older
        // INTENT snapshot, so keep the root's last observed consumption.
        let mut pending: Vec<_> = self.ledger.pending.values().cloned().collect();
        pending.sort_by_key(|b| std::cmp::Reverse(b["seq"].int().ok()));
        for b in pending {
            let (phase, status) = if b["phase"].text() == "ACCEPT" {
                ("ABORT", "ABORT_BEFORE_INTENT")
            } else if b["effect"].is_null() {
                ("ABORT", "ABORT_LOCAL")
            } else {
                ("REVIEW", "PENDING_REVIEW")
            };
            let mut fields = Value::Object(host_api::Object::new());
            for k in [
                "root",
                "parent",
                "request",
                "actor",
                "provider",
                "artifact",
                "plugin_version",
                "schema",
                "command",
                "input",
                "input_hash",
                "scope",
                "effect",
                "approval",
                "epoch",
                "plan",
            ] {
                fields.put(k, &b[k]);
            }
            let saved = self
                .ledger
                .budgets
                .get(b["root"].text())
                .ok_or_else(|| error("BROKEN_CHAIN", "missing recovery budget"))?;
            fields.put("budget", saved.clone().with("depth", &b["budget"]["depth"]));
            fields.put("detail",obj!{"from"=>&b["seq"],"source_session"=>&b["session"],"redacted"=>b["detail"]["redacted"].flag()});
            let terminal = self.append(phase, status, &fields)?;
            resolved.push(receipt(&terminal));
        }
        if let Some(session) = self.ledger.active_session.clone() {
            self.append(
                "SESSION_ABORT",
                "UNCLEAN",
                &obj! {"detail"=>obj!{"source_session"=>session}},
            )?;
        }
        Ok(
            obj! {"kind"=>"recovery","before"=>before,"after"=>self.ledger.checkpoint(),"resolved"=>resolved,
            "snapshot"=>self.ledger.snapshot(),"unobserved_interval"=>"unknown","redispatched"=>0},
        )
    }

    pub fn subscribe(&mut self) -> Result<Value> {
        self.refresh()?;
        if !self.ledger.ready
            || !self.policy.notifications
            || !self.ledger.authority["subscribe"].flag()
            || self.guard().is_err()
        {
            self.append("SUBSCRIBE_DENY", "SUBSCRIPTION_DENIED", &obj!())?;
            return Err(error("SUBSCRIPTION_DENIED", "subscribe"));
        }
        self.append(
            "SUBSCRIBE",
            "OK",
            &obj! {"detail"=>obj!{"subscriber"=>OPERATOR}},
        )
    }
    pub fn unsubscribe(&mut self) -> Result<Value> {
        self.append(
            "UNSUBSCRIBE",
            "OK",
            &obj! {"detail"=>obj!{"subscriber"=>OPERATOR}},
        )
    }
    pub fn poll(&mut self, replay: bool) -> Result<Vec<Value>> {
        let mut batch = vec![];
        for event in self.ledger.events.clone() {
            let duplicate = self.ledger.delivered.contains(event["id"].text());
            if duplicate && !replay {
                continue;
            }
            self.refresh()?;
            let guard = self.guard();
            if !self.ledger.subscribed
                || !self.policy.notifications
                || !self.ledger.authority["subscribe"].flag()
                || guard.is_err()
            {
                self.append(
                    "DELIVERY_DENY",
                    "SUBSCRIPTION_DENIED",
                    &obj! {"detail"=>obj!{"event_id"=>&event["id"]}},
                )?;
                break;
            }
            let phase = if duplicate { "DUPLICATE" } else { "DELIVER" };
            let b = self.write(
                phase,
                "OK",
                &obj! {"event"=>&event,"detail"=>obj!{"subscriber"=>OPERATOR}},
                Write::Protected(guard?),
            )?;
            batch.push(obj!{"kind"=>"notification","event"=>event,"duplicate"=>duplicate,"audit_ref"=>&b["seq"]});
        }
        Ok(batch)
    }
}
