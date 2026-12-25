//! A deliberately faulty process used only by the test package.
use serde_json::{Value, json};
use std::{
    fs::OpenOptions,
    io::{self, Read, Write},
    time::Duration,
};

fn send(value: &Value) -> io::Result<()> {
    let raw = serde_json::to_vec(value)?;
    let mut w = io::stdout().lock();
    w.write_all(&(raw.len() as u32).to_le_bytes())?;
    w.write_all(&raw)?;
    w.flush()
}

fn main() -> io::Result<()> {
    let mut rd = io::stdin().lock();
    let mut id = String::new();
    loop {
        let mut len = [0; 4];
        rd.read_exact(&mut len)?;
        let n = u32::from_le_bytes(len) as usize;
        if n > 16384 {
            std::process::exit(80);
        }
        let mut raw = vec![0; n];
        rd.read_exact(&mut raw)?;
        let msg: Value = serde_json::from_slice(&raw)?;
        match msg["op"].as_str() {
            Some("probe") => {
                let file = msg["canary"].as_str().unwrap();
                let read = std::fs::read(file).err().and_then(|e| e.raw_os_error());
                let write = OpenOptions::new()
                    .write(true)
                    .open(file)
                    .err()
                    .and_then(|e| e.raw_os_error());
                let local = std::fs::File::create_new("forbidden.txt")
                    .err()
                    .and_then(|e| e.raw_os_error());
                send(
                    &json!({"read":read,"write":write,"local":local,"environment":std::env::var_os("BE_HOST_ONLY").is_none()}),
                )?;
            }
            Some("activate") => {
                id = msg["id"].as_str().unwrap().to_string();
                match id.as_str() {
                    "test.exit" => std::process::exit(73),
                    "test.hang" => std::thread::sleep(Duration::from_secs(20)),
                    "test.flood" => {
                        io::stdout().write_all(&u32::MAX.to_le_bytes())?;
                        io::stdout().flush()?;
                        continue;
                    }
                    "test.bad-wire" => {
                        send(&json!({"wire":99,"op":"ready"}))?;
                        continue;
                    }
                    _ => {}
                }
                send(
                    &json!({"wire":1,"op":"ready","id":id,"version":"0.1.0","commands":msg["commands"]}),
                )?;
            }
            Some("invoke") => {
                let req = &msg["request"];
                let speed = &msg["args"]["speed"];
                let reply = match id.as_str() {
                    "test.crash" => std::process::exit(74),
                    "test.timeout" => {
                        std::thread::sleep(Duration::from_secs(20));
                        return Ok(());
                    }
                    "test.fail" => {
                        json!({"wire":1,"op":"error","request":req,"code":"HANDLER_FAILED"})
                    }
                    "test.invalid" => {
                        json!({"wire":1,"op":"stage","request":req,"patch":{"speed":-1}})
                    }
                    "test.self-approve" => {
                        json!({"wire":1,"op":"stage","request":req,"patch":{"speed":speed},"approval":"root"})
                    }
                    "test.child" | "test.recursive" | "test.nested" => {
                        let command = if id == "test.recursive" {
                            &msg["command"]
                        } else {
                            &json!("scene.ball.set@1")
                        };
                        let target = if id == "test.child" {
                            "scene/release/ball"
                        } else {
                            "scene/draft/ball"
                        };
                        json!({"wire":1,"op":"child","request":req,"patch":{"speed":speed},
                            "child":{"command":command,"key":format!("child-{}",req.as_str().unwrap()),"expected_version":7,"args":{"speed":speed,"target":target}}})
                    }
                    _ => json!({"wire":1,"op":"stage","request":req,"patch":{"speed":speed}}),
                };
                send(&reply)?;
            }
            Some("stop") => {
                send(&json!({"wire":1,"op":"stopped"}))?;
                return Ok(());
            }
            _ => std::process::exit(81),
        }
    }
}
