//! The sample owns the meaning of its fields. It cannot commit or emit notifications.
use serde_json::{Value, json};
use std::io::{self, Read, Write};

const LIMIT: usize = 16_384;

fn stage(args: &Value, state: &Value) -> Option<Value> {
    let speed = args.get("speed")?.as_i64()?;
    if !(1..=1_000_000).contains(&speed)
        || args.as_object()?.len() != 2
        || args["target"] != "scene/draft/ball"
        || state["phase"] != "READY"
        || state["v"] != 0
        || state["x"] != 0
        || state["total_hits"] != 0
        || state.as_object()?.len() != 5
        || !state["speed"].is_i64()
    {
        return None;
    }
    Some(json!({"speed":speed}))
}

fn serve(mut input: impl Read, mut output: impl Write) -> io::Result<()> {
    let invalid = || io::Error::new(io::ErrorKind::InvalidData, "invalid plugin frame");
    let mut active = false;
    loop {
        let mut header = [0; 4];
        input.read_exact(&mut header)?;
        let len = u32::from_le_bytes(header) as usize;
        if !(1..=LIMIT).contains(&len) {
            return Err(invalid());
        }
        let mut buf = vec![0; len];
        input.read_exact(&mut buf)?;
        let frame: Value = serde_json::from_slice(&buf).map_err(|_| invalid())?;
        if frame["wire"] != 1 {
            return Err(invalid());
        }
        let stop = frame["op"] == "stop";
        let reply = match frame["op"].as_str() {
            Some("activate")
                if !active
                    && frame["id"] == "example.ball"
                    && frame["version"] == env!("CARGO_PKG_VERSION") =>
            {
                active = true;
                json!({"wire":1,"op":"ready","id":"example.ball","version":env!("CARGO_PKG_VERSION"),"commands":["scene.ball.set@1"]})
            }
            Some("invoke") if active && frame["command"] == "scene.ball.set@1" => {
                match stage(&frame["args"], &frame["state"]) {
                    Some(patch) => {
                        json!({"wire":1,"op":"stage","request":frame["request"],"patch":patch})
                    }
                    None => {
                        json!({"wire":1,"op":"error","request":frame["request"],"code":"HANDLER_FAILED"})
                    }
                }
            }
            Some("stop") if active => json!({"wire":1,"op":"stopped"}),
            _ => return Err(invalid()),
        };
        let bytes = serde_json::to_vec(&reply)?;
        if bytes.len() > LIMIT {
            return Err(invalid());
        }
        output.write_all(&(bytes.len() as u32).to_le_bytes())?;
        output.write_all(&bytes)?;
        output.flush()?;
        if stop {
            return Ok(());
        }
    }
}

fn main() -> io::Result<()> {
    serve(io::stdin().lock(), io::stdout().lock())
}

#[cfg(test)]
mod tests {
    use super::{LIMIT, serve, stage};
    use serde_json::json;
    #[test]
    fn configuration_is_only_a_patch() {
        let original = json!({"speed":1,"v":0,"x":0,"phase":"READY","total_hits":0});
        let args = json!({"speed":2,"target":"scene/draft/ball"});
        assert_eq!(stage(&args, &original), Some(json!({"speed":2})));
        assert_eq!(original["speed"], 1);
        for name in ["hit_flag", "hit_delta", "total_hits", "x", "v", "phase"] {
            let mut invalid = args.clone();
            invalid[name] = true.into();
            assert_eq!(stage(&invalid, &original), None);
        }
    }
    #[test]
    fn bounded_before_allocation() {
        let mut output = vec![];
        assert!(serve(&(LIMIT as u32 + 1).to_le_bytes()[..], &mut output).is_err());
        assert!(output.is_empty());
    }
}
