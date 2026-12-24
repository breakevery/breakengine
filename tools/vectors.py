"""Independent reference encoder. Never overwrites an existing fixture."""
from hashlib import sha256
from pathlib import Path
import argparse
import json

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
BODY = "5e34cc224004c712ed84a9f64b9ad035d2b40e888e483350d70497e165381c85"
FILE = "8a88d92332a97f89566a8bab23cb6668743fdb9a0eff8975617d9878bd7632ce"


def digest(raw):
    return sha256(raw).hexdigest()


def d1():
    words = ["BEA-d1", "sha256", "demo/1", "1", "0" * 64, "s1", "tester",
             "linux-cli", "draft-v1", "-", "-", "-", "OPEN", "-", "-", "-",
             "-", "-", "-", "-", "OK", "7", "1", digest(b"7|1")]
    body = "|".join(words).encode("ascii")
    line = body + b"|" + digest(body).encode("ascii") + b"\n"
    if len(words) != 24 or (len(line), digest(body), digest(line)) != (279, BODY, FILE):
        raise ValueError("BEA-d1 encoding drift")
    print("BEA-d1", len(line), digest(body), digest(line))
    return {"audit_0001.bin": line, "audit_0001.hash": (BODY + "\n").encode(),
            "audit_0001.sha256": (FILE + "  audit_0001.bin\n").encode()}


def g1():
    def encode(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    state = {"counter": 42}
    fields = ("request root parent provider plugin_version artifact command schema plan approval "
              "scope input input_hash output output_hash origin event effect step budget")
    body = dict.fromkeys(fields.split())
    body.update(format="BEA-g1-exp1", algorithm="sha256", project="sample", segment=1, seq=1,
                prev="0" * 64, session="bootstrap", actor="deployment-owner", host="test-host",
                at=1234, phase="INIT", policy="draft-v1", epoch=0, status="OK", version=7,
                state=state, state_hash=digest(encode(state)), detail={})
    line = encode({"body": body, "hash": digest(encode(body))}) + b"\n"
    print("BEA-g1-exp1", len(line), digest(line))
    return {"g1_0001.bin": line}


def check(items, create=False):
    for name, raw in items.items():
        path = FIX / name
        if create and not path.exists():
            with path.open("xb") as stream:
                stream.write(raw)
        if path.read_bytes() != raw:
            raise ValueError("fixture mismatch " + name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--create", action="store_true")
    options = parser.parse_args()
    check(d1(), options.create)
    check(g1(), options.create)
