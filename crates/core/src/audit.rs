use host_api::{Codec, Value, obj};

/// Historical experimental sample, always independent from the G1 chain.
pub fn first_d1(codec: &impl Codec) -> Vec<u8> {
    let null_hash = "0".repeat(64);
    let state = codec.sha256(b"7|1");
    let fields = [
        "BEA-d1",
        "sha256",
        "demo/1",
        "1",
        &null_hash,
        "s1",
        "tester",
        "linux-cli",
        "draft-v1",
        "-",
        "-",
        "-",
        "OPEN",
        "-",
        "-",
        "-",
        "-",
        "-",
        "-",
        "-",
        "OK",
        "7",
        "1",
        &state,
    ];
    let body = fields.join("|");
    format!("{body}|{}\n", codec.sha256(body.as_bytes())).into_bytes()
}

pub const FORMAT: &str = "BEA-g1-exp1";
pub const NORMAL: &str = "draft-v1";

pub fn first_body(
    project: &str,
    identity: &str,
    time: i64,
    version: i64,
    state: &Value,
    codec: &impl Codec,
) -> Value {
    let n = Value::Null;
    obj! {
        "format"=>FORMAT, "algorithm"=>"sha256", "project"=>project, "segment"=>1,
        "seq"=>1, "prev"=>"0".repeat(64), "session"=>"bootstrap", "actor"=>"deployment-owner",
        "host"=>identity, "at"=>time, "phase"=>"INIT", "request"=>&n, "root"=>&n,
        "parent"=>&n, "provider"=>&n, "plugin_version"=>&n, "artifact"=>&n,
        "command"=>&n, "schema"=>&n, "plan"=>&n, "policy"=>NORMAL, "approval"=>&n,
        "epoch"=>0, "scope"=>&n, "input"=>&n, "input_hash"=>&n, "status"=>"OK",
        "version"=>version, "state"=>state, "state_hash"=>codec.digest(state),
        "output"=>&n, "output_hash"=>&n, "origin"=>&n, "event"=>&n, "effect"=>&n,
        "step"=>&n, "budget"=>&n, "detail"=>obj!()
    }
}

pub fn seal(body: Value, codec: &impl Codec) -> Value {
    let hash = codec.digest(&body);
    obj! {"body"=>body, "hash"=>hash}
}
