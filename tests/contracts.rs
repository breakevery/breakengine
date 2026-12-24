use breakengine_cli::codec::{Json, parse};
use breakengine_core::audit::{first_body, first_d1, seal};
use host_api::{Codec, obj};

#[test]
fn immutable_d1_vector() {
    let bytes = first_d1(&Json);
    assert_eq!(bytes.len(), 279);
    assert_eq!(&bytes, include_bytes!("fixtures/audit_0001.bin"));
    assert_eq!(
        Json.sha256(&bytes[..bytes.len() - 66]),
        include_str!("fixtures/audit_0001.hash").trim()
    );
    assert_eq!(
        Json.sha256(&bytes),
        include_str!("fixtures/audit_0001.sha256")
            .split_whitespace()
            .next()
            .unwrap()
    );
}

#[test]
fn independent_g1_vector() {
    let state = obj! {"counter"=>42};
    let body = first_body("sample", "test-host", 1234, 7, &state, &Json);
    let mut encoded = Json.encode(&seal(body, &Json));
    encoded.push(b'\n');
    assert_eq!(encoded, include_bytes!("fixtures/g1_0001.bin"));
}

#[test]
fn unambiguous_wire_values() {
    for bad in [
        r#"{"a":1,"a":2}"#,
        r#"{"a":{"k":1,"k":2}}"#,
        "0.25",
        "1e5",
        "18446744073709551615",
        "null true",
    ] {
        assert!(parse(bad.as_bytes()).is_err(), "{bad}");
    }
    assert_eq!(
        parse(br#"{"n":0,"b":true}"#).unwrap(),
        obj! {"b"=>true,"n"=>0}
    );
}
