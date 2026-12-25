//! Admission, authority intersection, bounded delegation and atomic completion.
use crate::{
    history::{key_for, receipt},
    plan::{Binding, identifier, resource, valid_patch},
    runtime::{OPERATOR, Runtime},
};
use host_api::{Guard, Host, Result, Value, Write, error, obj};

struct Budget {
    calls: i64,
    bytes: i64,
    until: i64,
    deadline: i64,
}
struct Context {
    root: String,
    parent: Option<String>,
    actor: String,
    depth: i64,
    scope: Option<String>,
}

impl Budget {
    fn describe(&self, depth: i64) -> Value {
        obj! {"calls"=>self.calls.max(0),"bytes"=>self.bytes.max(0),"depth"=>depth,"deadline"=>self.deadline}
    }
}

fn limited_request(input: &Value, binding: Option<&Binding>) -> bool {
    input.has_exact(&["command", "key", "expected_version", "args"])
        && identifier(input["key"].text())
        && input["expected_version"].int().is_ok()
        && resource(input["args"]["target"].text())
        && binding.is_some_and(|b| {
            input["args"].map().is_ok_and(|args| {
                args.iter().all(|(k, v)| {
                    k == "target" || (!b.command["input"][k].is_null() && v.int().is_ok())
                })
            })
        })
}

fn args_without_target(input: &Value) -> Value {
    let mut args = input["args"].map().cloned().unwrap_or_default();
    args.remove("target");
    Value::Object(args)
}

impl<H: Host> Runtime<H> {
    /// Syntactically unframeable input is not assigned a business request ID.
    pub fn transport_error(&mut self, code: &'static str) -> Result<Value> {
        let b = self.append("TRANSPORT", code, &obj!())?;
        Ok(obj! {"kind"=>"transport","error"=>code,"audit_ref"=>&b["seq"]})
    }
    pub fn invoke(&mut self, input: &Value) -> Result<Value> {
        if input.map().is_err() {
            return self.transport_error("NOT_A_REQUEST");
        }
        let mut budget = Budget {
            calls: self.policy.max_calls,
            bytes: self.policy.max_bytes,
            until: self.adapter.monotonic_ms() + self.policy.max_ms,
            deadline: self.adapter.now_ms() + self.policy.max_ms,
        };
        let ctx = Context {
            root: String::new(),
            parent: None,
            actor: OPERATOR.to_string(),
            depth: 0,
            scope: None,
        };
        self.execute(input, ctx, &mut budget)
    }

    /// A notification cannot mint a fresh root or reset time and quantity limits.
    pub fn continue_event(&mut self, event_id: &str, input: &Value) -> Result<Value> {
        self.refresh()?;
        if !self.ledger.subscribed
            || !self.ledger.delivered.contains(event_id)
            || !self.policy.notifications
            || !self.ledger.authority["subscribe"].flag()
        {
            return Err(error("SUBSCRIPTION_DENIED", "event continuation"));
        }
        let event = self
            .ledger
            .events
            .iter()
            .find(|e| e["id"].text() == event_id)
            .ok_or_else(|| error("UNKNOWN_EVENT", "event cursor"))?;
        let origin = self.ledger.body(event["seq"].int()?);
        if origin["approval"] != self.ledger.authority["ref"]
            || origin["epoch"] != self.ledger.authority["epoch"]
        {
            return Err(error("SUBSCRIPTION_DENIED", "stale event authority"));
        }
        let saved = self
            .ledger
            .budgets
            .get(origin["root"].text())
            .ok_or_else(|| error("BROKEN_CHAIN", "missing event budget"))?;
        let deadline = saved["deadline"].int()?;
        let mut budget = Budget {
            calls: saved["calls"].int()?.min(self.policy.max_calls),
            bytes: saved["bytes"].int()?.min(self.policy.max_bytes),
            until: self.adapter.monotonic_ms()
                + (deadline - self.adapter.now_ms()).clamp(0, self.policy.max_ms),
            deadline,
        };
        let context = Context {
            root: origin["root"].string()?.to_owned(),
            parent: Some(origin["request"].string()?.into()),
            actor: OPERATOR.to_string(),
            depth: origin["budget"]["depth"].int()? + 1,
            scope: Some(origin["scope"].string()?.into()),
        };
        self.execute(input, context, &mut budget)
    }
    fn permission(&self, b: &Binding, scope: &str, ctx: &Context) -> Result<Guard> {
        let guard = self.guard()?;
        let grant = &self.ledger.authority;
        let name = b.command["name"].text();
        let right = format!("{}:{}", b.command["action"].text(), scope);
        if ctx.scope.as_deref().is_some_and(|parent| parent != scope) {
            return Err(error("CHILD_SCOPE_DENIED", "parent"));
        }
        if !self.policy.allowed.contains(&right) {
            return Err(error("SCOPE_DENIED", "deployment policy"));
        }
        if !b.provider["permissions"].contains(&right) {
            return Err(error("DECLARATION_DENIED", "provider"));
        }
        if !grant["rights"].contains(&right) || !grant["commands"].contains(name) {
            return Err(error("APPROVAL_DENIED", "grant"));
        }
        if !self.policy.ceiling.contains(&right) {
            return Err(error("SESSION_DENIED", "ceiling"));
        }
        let id = b.provider["id"].text();
        if grant["artifacts"][id] != b.provider["artifact"]
            || self.adapter.artifact(id)? != b.provider["artifact"].text()
        {
            return Err(error("ARTIFACT_CHANGED", id));
        }
        Ok(guard)
    }
    fn end_request(&mut self, phase: &str, code: &str, fields: &Value) -> Result<Value> {
        self.refresh()?;
        let body = self.append(phase, code, fields)?;
        Ok(receipt(&body))
    }
    fn execute(&mut self, input: &Value, mut ctx: Context, budget: &mut Budget) -> Result<Value> {
        self.refresh()?;
        if !self.serving()
            || !self.ledger.ready
            || self.ledger.active_session.as_deref() != Some(self.session.as_str())
        {
            return Err(error("NOT_READY", "no active session"));
        }
        let id = format!("q{}", self.ledger.seq() + 1);
        if ctx.root.is_empty() {
            ctx.root = id.clone();
        }
        let binding = self.registry.get(input["command"].text()).cloned();
        let safe = limited_request(input, binding.as_ref());
        let scope = input["args"]["target"].text();
        budget.calls -= 1;
        budget.bytes -= self.adapter.encode(input).len() as i64;
        let mut fields = obj! {
            "actor"=>&ctx.actor, "root"=>&ctx.root,"parent"=>ctx.parent.clone(),"request"=>&id,
            "command"=>binding.as_ref().map(|b|&b.command["name"]),
            "input"=>safe.then_some(input), "input_hash"=>self.adapter.digest(input),
            "scope"=>resource(scope).then_some(scope),"budget"=>budget.describe(ctx.depth),
            "detail"=>obj!{"redacted"=>!safe,"identity"=>"bound-session"}
        };
        if let Some(b) = &binding {
            fields.put("provider", &b.provider["id"]);
            fields.put("plugin_version", &b.provider["version"]);
            fields.put("artifact", &b.provider["artifact"]);
            fields.put("schema", &b.command["schema"]);
            if b.command["effect"].text() == "simulated" {
                fields.put("effect", format!("sim-{id}"));
            }
        }
        let accepted = self.append("ACCEPT", "ACCEPTED", &fields)?;
        self.adapter.barrier("accepted", &accepted)?;
        let Some(b) = binding else {
            return self.end_request("DENY", "UNKNOWN_COMMAND", &fields);
        };
        let args = args_without_target(input);
        if !safe || !valid_patch(&args, &b.command["input"]) || input["expected_version"].int()? < 0
        {
            return self.end_request("DENY", "INVALID_INPUT", &fields);
        }
        let exhausted = if ctx.depth > self.policy.max_depth {
            Some("DEPTH_LIMIT")
        } else if budget.calls < 0 {
            Some("CALL_LIMIT")
        } else if budget.bytes < 0 {
            Some("RESOURCE_LIMIT")
        } else if self.adapter.monotonic_ms() >= budget.until {
            Some("TIME_LIMIT")
        } else {
            None
        };
        if let Some(code) = exhausted {
            return self.end_request("DENY", code, &fields);
        }
        let guard = match self.permission(&b, scope, &ctx) {
            Ok(g) => g,
            Err(e) => return self.end_request("DENY", e.code, &fields),
        };
        let key = key_for(&accepted);
        if let Some(prior) = self.ledger.keys.get(&key).cloned() {
            if !self.policy.read || !self.ledger.authority["read"].flag() {
                return self.end_request("DENY", "READ_DENIED", &fields);
            }
            fields.put("origin", &prior["seq"]);
            if prior["input_hash"] != accepted["input_hash"] {
                return self.end_request("DENY", "KEY_CONFLICT", &fields);
            }
            if prior["phase"].text() == "REVIEW" {
                return self.end_request("DENY", "PENDING_REVIEW", &fields);
            }
            fields.put("output", &prior["output"]);
            fields.put(
                "detail",
                obj! {"original_request"=>&prior["request"],"original_version"=>&prior["version"]},
            );
            return self.end_request("REPLAY", "REPLAYED", &fields);
        }
        if self
            .ledger
            .pending
            .values()
            .any(|p| p["request"].text() != id && key_for(p) == key)
        {
            return self.end_request("DENY", "IN_FLIGHT", &fields);
        }
        if input["expected_version"].int()? != self.ledger.version {
            return self.end_request("DENY", "VERSION_CONFLICT", &fields);
        }
        let intent = self.write(
            "INTENT",
            "DURABLE",
            &fields,
            Write::Protected(guard.clone()),
        )?;
        self.adapter.barrier("intent", &intent)?;
        self.refresh()?;
        match self.permission(&b, scope, &ctx) {
            Ok(latest) if latest == guard => {}
            Err(e)
                if matches!(
                    e.code,
                    "ARTIFACT_CHANGED" | "PLAN_CHANGED" | "MISSING_ARTIFACT"
                ) =>
            {
                return self.end_request("FAIL", e.code, &fields);
            }
            _ => return self.end_request("FAIL", "AUTH_CHANGED", &fields),
        }
        let provider = b.provider["id"].text();
        let msg = obj! {"wire"=>1, "op"=>"invoke","request"=>&id,"command"=>&input["command"],
        "args"=>&input["args"],"state"=>&self.ledger.state};
        let remaining = budget.until - self.adapter.monotonic_ms();
        if remaining <= 0 {
            return self.end_request("FAIL", "TIME_LIMIT", &fields);
        }
        let response = self.adapter.dispatch(
            provider,
            &msg,
            remaining.min(b.command["timeout_ms"].int()?),
        );
        let reply = match response {
            Ok(value) => value,
            Err(e) => {
                let answer = if !fields["effect"].is_null() {
                    self.end_request("REVIEW", "PENDING_REVIEW", &fields)?
                } else {
                    self.end_request("FAIL", e.code, &fields)?
                };
                if matches!(
                    e.code,
                    "PLUGIN_EXIT" | "PLUGIN_TIMEOUT" | "FRAME_LIMIT" | "INVALID_JSON"
                ) {
                    self.retire(provider, e.code)?;
                }
                return Ok(answer);
            }
        };
        if reply["wire"].int() != Ok(1) || reply["request"].text() != id {
            return self.end_request("FAIL", "INVALID_OUTPUT", &fields);
        }
        if reply["op"].text() == "error" {
            return self.end_request("FAIL", "HANDLER_FAILED", &fields);
        }
        if reply["op"].text() == "child"
            && reply.has_exact(&["wire", "op", "request", "child", "patch"])
        {
            // No storage transaction survives dispatch or a nested invocation.
            let nested = Context {
                root: ctx.root.clone(),
                parent: Some(id.clone()),
                actor: format!("plugin-{provider}"),
                depth: ctx.depth + 1,
                scope: Some(scope.into()),
            };
            let child = self.execute(&reply["child"], nested, budget)?;
            fields.put("budget", budget.describe(ctx.depth));
            fields.put(
                "detail",
                obj! {"child"=>&child["request"],"child_status"=>&child["status"]},
            );
            if !matches!(child["status"].text(), "OK" | "REPLAYED") {
                return self.end_request("FAIL", "CHILD_DENIED", &fields);
            }
        } else if reply["op"].text() != "stage"
            || !reply.has_exact(&["wire", "op", "request", "patch"])
        {
            return self.end_request("FAIL", "INVALID_OUTPUT", &fields);
        }
        let patch = &reply["patch"];
        if !valid_patch(patch, &b.command["output"]) || *patch != args {
            return self.end_request("FAIL", "INVALID_OUTPUT", &fields);
        }
        self.adapter.barrier(
            "staged",
            &obj! {"request"=>&id,"intent"=>&intent["seq"],
            "result_hash"=>self.adapter.digest(patch),"version"=>self.ledger.version},
        )?;
        self.refresh()?;
        if self.ledger.version != guard.version {
            return self.end_request("FAIL", "VERSION_CONFLICT", &fields);
        }
        if self.adapter.monotonic_ms() >= budget.until {
            return self.end_request("FAIL", "TIME_LIMIT", &fields);
        }
        match self.permission(&b, scope, &ctx) {
            Ok(latest) if latest == guard => {}
            Err(e)
                if matches!(
                    e.code,
                    "ARTIFACT_CHANGED" | "PLAN_CHANGED" | "MISSING_ARTIFACT"
                ) =>
            {
                return self.end_request("FAIL", e.code, &fields);
            }
            _ => {
                fields.put("detail",obj!{"intent_epoch"=>guard.epoch,"current_epoch"=>&self.ledger.authority["epoch"]});
                return self.end_request("FAIL", "AUTH_CHANGED", &fields);
            }
        }
        if !fields["effect"].is_null() {
            return self.end_request("REVIEW", "PENDING_REVIEW", &fields);
        }
        let state = crate::mechanisms::project(&self.ledger.state, patch)?;
        let seq = self.ledger.seq() + 1;
        let event = obj! {"id"=>format!("e{seq}"),"request"=>&id,"root"=>&ctx.root,"seq"=>seq,
        "topic"=>&b.command["topic"],"schema"=>"notice@1","step"=>Value::Null};
        let conclusion = fields
            .clone()
            .with("state", state)
            .with("version", guard.version + 1)
            .with("output", patch)
            .with("event", event);
        let committed = match self.write("COMMIT", "OK", &conclusion, Write::Protected(guard)) {
            Ok(body) => body,
            Err(e) if matches!(e.code, "AUTH_CHANGED" | "VERSION_CONFLICT") => {
                return self.end_request("FAIL", e.code, &fields);
            }
            Err(e) => return Err(e),
        };
        self.adapter.barrier("committed", &committed)?;
        Ok(receipt(&committed))
    }
}
