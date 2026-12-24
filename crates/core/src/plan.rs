//! Pure manifest resolution. All registrations remain private until activation.
use host_api::{Codec, Result, Value, error, obj};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug)]
pub struct Binding {
    pub provider: Value,
    pub command: Value,
}

#[derive(Clone, Debug)]
pub struct Plan {
    pub id: String,
    pub lock: Value,
    pub order: Vec<Value>,
    pub commands: BTreeMap<String, Binding>,
    pub initial: Value,
}

pub fn identifier(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

pub fn resource(s: &str) -> bool {
    s.len() <= 192 && s.split('/').all(|v| identifier(v) && v != "." && v != "..")
}

pub fn hex_hash(v: &Value) -> bool {
    v.text().len() == 64
        && v.text()
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn schema(rules: &Value, initial: &Value) -> bool {
    rules.map().is_ok_and(|m| {
        !m.is_empty()
            && m.len() <= 16
            && m.iter().all(|(k, r)| {
                identifier(k)
                    && !initial[k].is_null()
                    && r.has_exact(&["min", "max"])
                    && matches!((r["min"].int(),r["max"].int()), (Ok(a),Ok(b)) if a<=b)
            })
    })
}

pub fn valid_patch(patch: &Value, rules: &Value) -> bool {
    let (Ok(values), Ok(schema)) = (patch.map(), rules.map()) else {
        return false;
    };
    values.len()==schema.len() && schema.iter().all(|(key, rule)|
        matches!((patch[key].int(),rule["min"].int(),rule["max"].int()), (Ok(n),Ok(lo),Ok(hi)) if (lo..=hi).contains(&n)))
}

fn visit(
    id: &str,
    nodes: &BTreeMap<String, Value>,
    stack: &mut Vec<String>,
    seen: &mut BTreeSet<String>,
    result: &mut Vec<Value>,
) -> Result<()> {
    if seen.contains(id) {
        return Ok(());
    }
    if stack.iter().any(|item| item == id) {
        stack.push(id.into());
        return Err(error("DEPENDENCY_CYCLE", stack.join(" -> ")));
    }
    stack.push(id.into());
    let node = nodes
        .get(id)
        .ok_or_else(|| error("MISSING_DEPENDENCY", stack.join(" -> ")))?;
    for dep in node["requires"].list()? {
        visit(dep.string()?, nodes, stack, seen, result)?;
    }
    stack.pop();
    seen.insert(id.into());
    result.push(node.clone());
    Ok(())
}

fn check_command(c: &Value, initial: &Value) -> Result<()> {
    let valid_name = |s: &str| {
        s.strip_suffix("@1")
            .is_some_and(|name| identifier(name) && name.contains('.'))
    };
    if !c.has_exact(&[
        "name",
        "schema",
        "input",
        "output",
        "action",
        "effect",
        "topic",
        "timeout_ms",
    ]) || !valid_name(c["name"].text())
        || c["schema"].text() != "scalar-patch@1"
        || c["action"].text() != "state.write"
        || !matches!(c["effect"].text(), "local" | "simulated")
        || !valid_name(c["topic"].text())
        || !matches!(c["timeout_ms"].int(), Ok(1..=5000))
        || !schema(&c["input"], initial)
        || !schema(&c["output"], initial)
        || c["input"] != c["output"]
    {
        return Err(error("INVALID_MANIFEST", "command schema"));
    }
    Ok(())
}

impl Plan {
    pub fn resolve(
        raw: &Value,
        artifacts: &Value,
        target: &str,
        codec: &impl Codec,
    ) -> Result<Self> {
        let initial = &raw["initial"];
        if !raw.has_exact(&["format", "policy", "initial", "plugins"])
            || raw["format"].text() != "BE-plan-exp1"
            || raw["policy"].text() != crate::audit::NORMAL
            || !initial.has_exact(&["version", "state"])
            || !matches!(initial["version"].int(), Ok(0..=1_000_000_000))
            || !initial["state"].map().is_ok_and(|m| {
                (1..=64).contains(&m.len())
                    && m.iter()
                        .all(|(k, v)| identifier(k) && (v.int().is_ok() || identifier(v.text())))
            })
        {
            return Err(error("INVALID_MANIFEST", "format, policy or initial state"));
        }
        let plugins = raw["plugins"]
            .list()
            .map_err(|_| error("INVALID_MANIFEST", "plugins"))?;
        if !(1..=16).contains(&plugins.len()) {
            return Err(error("INVALID_MANIFEST", "provider count"));
        }
        let mut nodes = BTreeMap::new();
        let mut commands: BTreeMap<String, Binding> = BTreeMap::new();
        for plugin in plugins {
            let id = plugin["id"].text();
            if !identifier(id)
                || !plugin.has_exact(&[
                    "id",
                    "version",
                    "contract",
                    "mode",
                    "isolation",
                    "required",
                    "requires",
                    "permissions",
                    "optional",
                    "commands",
                ])
                || plugin["version"].text() != "0.1.0"
                || plugin["contract"].text() != "1.x"
                || !matches!(plugin["required"], Value::Bool(_))
                || !plugin["requires"]
                    .list()
                    .is_ok_and(|l| l.iter().all(|v| identifier(v.text())))
                || !plugin["commands"]
                    .list()
                    .is_ok_and(|l| (1..=16).contains(&l.len()))
                || !["permissions", "optional"].iter().all(|k| {
                    plugin[k].list().is_ok_and(|l| {
                        l.iter().all(|item| {
                            item.text()
                                .split_once(':')
                                .is_some_and(|(a, r)| identifier(a) && resource(r))
                        })
                    })
                })
            {
                return Err(error(
                    "INVALID_MANIFEST",
                    "provider, version or declaration",
                ));
            }
            if plugin["mode"].text() != "process"
                || plugin["isolation"].text() != "appcontainer-no-capabilities"
                || target != "windows-x86_64"
            {
                return Err(error("ISOLATION_UNAVAILABLE", id));
            }
            let bound = plugin.clone().with("artifact", &artifacts[id]);
            if nodes.insert(id.to_string(), bound.clone()).is_some() {
                return Err(error("DUPLICATE_PROVIDER", id));
            }
            for c in plugin["commands"].list()? {
                check_command(c, &initial["state"])?;
                let name = c["name"].text();
                if let Some(old) = commands.get(name) {
                    return Err(error(
                        "DUPLICATE_COMMAND",
                        format!("{} -> {name} <- {id}", old.provider["id"].text()),
                    ));
                }
                commands.insert(
                    name.into(),
                    Binding {
                        provider: bound.clone(),
                        command: c.clone(),
                    },
                );
            }
        }
        let mut order = vec![];
        let mut seen = BTreeSet::new();
        for id in nodes.keys() {
            visit(id, &nodes, &mut vec![], &mut seen, &mut order)?;
        }
        for p in &order {
            if !hex_hash(&p["artifact"]) {
                return Err(error("MISSING_ARTIFACT", p["id"].text()));
            }
        }
        let resolved = obj! {"manifest"=>raw, "artifacts"=>artifacts, "target"=>target,
        "order"=>order.iter().map(|p|p["id"].clone()).collect::<Vec<_>>()};
        let id = codec.digest(&resolved);
        let lock = obj! {"format"=>"BE-lock-exp1","project_plan"=>&id,"manifest_hash"=>codec.digest(raw),
        "artifacts"=>artifacts,"target"=>target,"order"=>&resolved["order"],
        "policy"=>&raw["policy"],"source"=>"test-local"};
        Ok(Self {
            id,
            lock,
            order,
            commands,
            initial: initial.clone(),
        })
    }
    pub fn compare(&self, old: &Value) -> Result<()> {
        if self.lock["artifacts"] != old["artifacts"] {
            return Err(error("ARTIFACT_CHANGED", "lock mismatch"));
        }
        if &self.lock != old {
            return Err(error("PLAN_CHANGED", "lock mismatch"));
        }
        Ok(())
    }
}
