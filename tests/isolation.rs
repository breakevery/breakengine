//! Exercises a real, untrusted test process, independent of the production plug-in.
use breakengine_cli::{codec::Json, sandbox::Child};
use host_api::Codec;
use serde_json::{Value, json};
use std::{env, fs, path::Path};

fn launch() -> Child {
    let path = Path::new(env!("CARGO_BIN_EXE_fault-provider"));
    let digest = Json.sha256(&fs::read(path).unwrap());
    Child::spawn(path, &digest).expect("required Windows AppContainer launch")
}

#[test]
fn private_fixture_denied_and_child_reaped() {
    let canary = env::temp_dir().join(format!("be-private-{}.txt", std::process::id()));
    fs::write(&canary, b"synthetic sentinel").unwrap();
    let mut child = launch();
    let input = json!({"wire":1,"op":"probe","canary":canary});
    let reply = child
        .rpc(serde_json::to_vec(&input).unwrap(), 3000)
        .unwrap();
    let result: Value = serde_json::from_slice(&reply).unwrap();
    assert_eq!(
        result,
        json!({"read":5,"write":5,"local":5,"environment":true})
    );
    assert_eq!(fs::read(&canary).unwrap(), b"synthetic sentinel");
    fs::remove_file(&canary).unwrap();
    assert_eq!(child.terminate(), Some(125));
    assert_eq!(child.wait(0), Some(125));
    if let Some(path) = env::var_os("BE_ARCH_DIR") {
        fs::create_dir_all(&path).unwrap();
        fs::write(
            Path::new(&path).join("isolation.json"),
            serde_json::to_vec_pretty(
                &json!({"windows_access_denied":result,"reaped_exit":child.wait(0)}),
            )
            .unwrap(),
        )
        .unwrap();
    }
}

#[test]
fn timeout_is_enforced() {
    let mut child = launch();
    let err = child
        .rpc(
            br#"{"wire":1,"op":"activate","id":"test.hang"}"#.to_vec(),
            300,
        )
        .unwrap_err();
    assert_eq!(err.code, "PLUGIN_TIMEOUT");
    assert_eq!(child.wait(0), Some(125));
}
