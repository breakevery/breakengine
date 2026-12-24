"""BreakEngine offline acceptance entry point (Windows x86_64)."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback

from harness import Evidence, EXT, ROOT, VERIFY, fingerprint, json_file, load, need, scrub, snapshot_files
from scenarios import demo, recovery


def environment():
    env = os.environ.copy()
    local = ROOT / ".local"
    if (local / "rustup").is_dir():
        env["CARGO_HOME"] = str(local / "cargo")
        env["RUSTUP_HOME"] = str(local / "rustup")
        env["PATH"] = str(local / "cargo" / "bin") + os.pathsep + env.get("PATH", "")
    env.update(CARGO_NET_OFFLINE="true", CARGO_INCREMENTAL="0", PYTHONDONTWRITEBYTECODE="1",
               PYTHONUTF8="1", RUSTUP_AUTO_INSTALL="0", CARGO_TERM_COLOR="never")
    env.setdefault("CARGO_TARGET_DIR", str(ROOT / "target"))
    env["CARGO_TARGET_DIR"] = str(Path(env["CARGO_TARGET_DIR"]).resolve())
    return env


def probe(args, env):
    return subprocess.run(args, cwd=ROOT, env=env, capture_output=True, timeout=90)


def doctor(env):
    report = dict(platform=platform.platform(), python=platform.python_version(),
                  supported_target="x86_64-pc-windows-msvc", missing=[], tools={}, artifacts={})
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        report["missing"].append("Windows x64 required for process isolation")
    if sys.version_info < (3, 10):
        report["missing"].append("Python 3.10+ required for controller and verifier")
    for tool, args in [("cargo", ["-V"]), ("rustc", ["-Vv"]), ("rustfmt", ["--version"]),
                       ("clippy-driver", ["-V"])]:
        path = shutil.which(tool, path=env["PATH"])
        if path is None:
            report["missing"].append(tool + " unavailable")
            continue
        result = probe([path, *args], env)
        report["tools"][tool] = result.stdout.decode("utf8", "replace").strip()
        if result.returncode:
            report["missing"].append(tool + " failed to start")
    if "cargo" in report["tools"]:
        r = probe(["cargo", "metadata", "--format-version", "1", "--all-features", "--locked", "--offline"], env)
        report["offline_metadata"] = r.returncode
        if r.returncode:
            report["missing"].append("locked registry dependencies unavailable")
        else:
            meta = json.loads(r.stdout)
            report["resolved_packages"] = len(meta["packages"])
    for name in ("ball", "breakengine", "be-lab", "fault-provider"):
        p = Path(env["CARGO_TARGET_DIR"]) / "debug" / (name + EXT)
        report["artifacts"][name] = dict(path=str(p), built=p.is_file())
    host = report["artifacts"]["breakengine"]
    if host["built"]:
        result = probe([host["path"], "doctor"], env)
        report["isolation"] = json.loads(result.stdout)
        if result.returncode:
            report["missing"].append("AppContainer/Job Object unavailable")
    else:
        report["isolation"] = "unprobed until first build"
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["missing"] else 0


def build(run):
    cmd = ["cargo", "build", "--workspace", "--locked", "--offline", "--jobs", str(run.jobs)]
    r = subprocess.run(cmd, env=run.env, cwd=ROOT, timeout=900)
    run.command(" ".join(cmd), r.returncode)
    need(all((run.bin / (p + EXT)).is_file() for p in ("ball", "breakengine", "be-lab", "fault-provider")),
         "missing required executable")


def summarize(run):
    payload = dict(run_id=run.run_id, action=run.action, start=run.started,
                   finish=datetime.now(timezone.utc).isoformat(), failure=run.problem,
                   cases=run.cases, commands=run.commands, status="fail" if run.problem else "pass")
    json_file(run.out / "results.json", payload)
    sums = snapshot_files(run.out)
    (run.out / "SHA256SUMS").write_text("".join(f"{digest}  {file}\n" for file, digest in sums.items()),
                                       encoding="ascii", newline="\n")
    print(payload["status"].upper(), run.out, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["doctor", "demo", "recovery"])
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 33))
    args = parser.parse_args()
    env = environment()
    if args.action == "doctor":
        return doctor(env)
    with tempfile.TemporaryDirectory(prefix="BE 本地 ") as tmp:
        scratch = Path(tmp)
        env.update(TMP=tmp, TEMP=tmp)
        run = Evidence(args.action, args.jobs, env, scratch)
        try:
            build(run)
            if args.action == "demo":
                demo(run)
            elif args.action == "recovery":
                recovery(run)
            need(run.cases, "no cases executed")
        except Exception as exc:
            run.problem = scrub(str(exc), env)[:800]
            traceback.print_exc()
        finally:
            summarize(run)
        return 1 if run.problem else 0


if __name__ == "__main__":
    sys.exit(main())
