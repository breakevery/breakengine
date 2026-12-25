//! K07 primitives. Logic advances explicitly. A configuration change never ticks.
use crate::plan::{hex_hash, identifier};
use host_api::{Codec, Result, Value, error, obj};
use std::collections::BTreeMap;

/// Reproducible named streams for simulation, never for secrets or project IDs.
/// Draws on one stream cannot consume draws from another.
#[derive(Clone, Debug)]
pub struct LogicClock {
    seed: i64,
    step: i64,
    draws: BTreeMap<String, i64>,
}

impl LogicClock {
    pub fn new(seed: i64) -> Self {
        Self {
            seed,
            step: 0,
            draws: BTreeMap::new(),
        }
    }
    pub fn step(&self) -> i64 {
        self.step
    }
    pub fn advance(&mut self) -> Result<i64> {
        self.step = self
            .step
            .checked_add(1)
            .ok_or_else(|| error("STEP_LIMIT", "clock exhausted"))?;
        self.draws.clear();
        Ok(self.step)
    }
    pub fn draw(&mut self, name: &str, codec: &impl Codec) -> Result<u64> {
        if !identifier(name) || (self.draws.len() >= 64 && !self.draws.contains_key(name)) {
            return Err(error("STREAM_LIMIT", "stream name or count"));
        }
        let count = self.draws.get(name).copied().unwrap_or(0);
        let digest = codec.digest(&obj! {"format"=>"BE-stream-exp1", "seed"=>self.seed,
        "step"=>self.step,"stream"=>name,"draw"=>count});
        if !hex_hash(&Value::from(&digest)) {
            return Err(error("BAD_DIGEST", "seeded stream"));
        }
        let sample =
            u64::from_str_radix(&digest[..16], 16).map_err(|_| error("BAD_DIGEST", "stream"))?;
        let next = count
            .checked_add(1)
            .ok_or_else(|| error("STREAM_LIMIT", "draw count"))?;
        self.draws.insert(name.to_owned(), next);
        Ok(sample)
    }
}

/// Register the authoritative scalar layout once, before loading any provider.
pub(crate) fn state_shape(state: &Value) -> bool {
    state.map().is_ok_and(|m| {
        (1..=64).contains(&m.len())
            && m.iter()
                .all(|(k, v)| identifier(k) && (v.int().is_ok() || identifier(v.text())))
    })
}

/// Applying a scalar command cannot introduce a field or change its type.
pub(crate) fn project(state: &Value, patch: &Value) -> Result<Value> {
    let mut next = state.clone();
    let changes = patch.map()?;
    if changes.is_empty() {
        return Err(error("INVALID_OUTPUT", "empty patch"));
    }
    for (k, v) in changes {
        if state[k].int().is_err() || v.int().is_err() {
            return Err(error(
                "INVALID_OUTPUT",
                "field not registered for a scalar update",
            ));
        }
        next.put(k, v);
    }
    Ok(next)
}
