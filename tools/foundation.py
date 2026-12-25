"""BreakEngine offline acceptance entry point for native Windows x86_64."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback

if sys.version_info < (3, 11):
    sys.exit("The offline controller needs Python 3.11 or newer with sqlite3 and tomllib.")

from fresh import fresh_run, source_hashes
from harness import Evidence, EXT, ROOT, need, scrub
from quality import METADATA, PROGRAMS, build, first_failures, workspace
from reporting import check_evidence, environment_record, revision, summarize
from scenarios import demo, recovery
import g1
import governance
import licenses


def environment():
    env = os.environ.copy()
    local = ROOT / ".local"
    if (local / "rustup").is_dir():
        env["CARGO_HOME"] = str(local / "cargo")
        env["RUSTUP_HOME"] = str(local / "rustup")
        env["PATH"] = str(local / "cargo" / "bin") + os.pathsep + env.get("PATH", "")
        # CreateProcess searches the parent's PATH for unqualified commands.
        os.environ["PATH"] = env["PATH"]
    env.update(CARGO_NET_OFFLINE="true", CARGO_INCREMENTAL="0", PYTHONDONTWRITEBYTECODE="1",
               PYTHONUTF8="1", RUSTUP_AUTO_INSTALL="0", CARGO_TERM_COLOR="never")
    env.setdefault("CARGO_TARGET_DIR", str(ROOT / "target"))
    env["CARGO_TARGET_DIR"] = str(Path(env["CARGO_TARGET_DIR"]).resolve())
    return env


def probe(args, env):
    return subprocess.run(args, cwd=ROOT, env=env, capture_output=True, timeout=90)


def windows_probe(env):
    """No profile creation or plugin execution. A real launch is tested separately."""
    import winreg
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = kernel.CreateJobObjectW(None, None)
    if job:
        kernel.CloseHandle(ctypes.c_void_p(job))
    api = ctypes.WinDLL("userenv")
    sid = ctypes.c_void_p()
    status = api.DeriveAppContainerSidFromAppContainerName("Breakevery.BreakEngine.Probe", ctypes.byref(sid))
    if status == 0 and sid:
        ctypes.WinDLL("advapi32").FreeSid(sid)
    vs = Path(env.get("PROGRAMFILES(X86)", "")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    tools = []
    if vs.is_file():
        result = probe([str(vs), "-products", "*", "-requires",
                        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                        "-property", "installationPath", "-utf8"], env)
        for location in result.stdout.decode("utf-8-sig").splitlines():
            tools += [p.parents[3].name for p in Path(location).glob("VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe")
                      if p.with_name("link.exe").is_file()]
    if not tools and all(shutil.which(t, path=env["PATH"]) for t in ["cl.exe", "link.exe"]):
        tools = ["on PATH"]
    kits = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows Kits\Installed Roots") as key:
            root = Path(winreg.QueryValueEx(key, "KitsRoot10")[0])
        kits = [p.name for p in (root / "Lib").glob("*") if
                (p / "um/x64/kernel32.lib").is_file() and (p / "ucrt/x64/ucrt.lib").is_file()]
    except OSError:
        if env.get("WINDOWSSDKDIR"):
            kits = ["developer environment"]
    return dict(job_available=bool(job), sid_derivation=(status == 0 and bool(sid)),
                launch_verified=False, msvc_x64=sorted(tools), sdk_x64=sorted(kits))


def inspect(env):
    report = dict(platform=platform.platform(), python=platform.python_version(),
                  supported_target="x86_64-pc-windows-msvc", missing=[], tools={}, artifacts={})
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        report["missing"].append("Windows x64 required for process isolation")
    else:
        try:
            windows = windows_probe(env)
            report["windows"] = windows
            for key in ["job_available", "sid_derivation", "msvc_x64", "sdk_x64"]:
                if not windows[key]:
                    report["missing"].append(key + " unavailable for native builds or isolated launch")
        except (AttributeError, OSError) as e:
            report["missing"].append("Windows probe failed " + str(e))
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
    if "rustc" in report["tools"]:
        rust = report["tools"]["rustc"]
        if "release: 1.88.0" not in rust or "host: " + report["supported_target"] not in rust:
            report["missing"].append("need 1.88.0-x86_64-pc-windows-msvc")
    if "cargo" in report["tools"]:
        r = probe(METADATA, env)
        report["offline_metadata"] = r.returncode
        if r.returncode:
            report["missing"].append("locked registry dependencies unavailable")
        else:
            meta = json.loads(r.stdout)
            report["resolved_packages"] = len(meta["packages"])
            try:
                report["checked_archives"] = len(licenses.audit(meta)["packages"])
            except (OSError, ValueError, KeyError, AssertionError) as e:
                report["missing"].append("offline inventory failed " + str(e))
    for name in PROGRAMS:
        p = Path(env["CARGO_TARGET_DIR"]) / "debug" / (name + EXT)
        report["artifacts"][name] = dict(path=str(p), built=p.is_file())
    report["note"] = "Missing binaries are built by demo, recovery or check. Only check proves process isolation."
    return report


def accept(run):
    source = source_hashes()
    repo = revision(run.env)
    prepared = inspect(run.env)
    need(not prepared["missing"], "offline prerequisites: " + ", ".join(prepared["missing"]))
    if run.action == "check":
        artifacts = workspace(run)
    else:
        artifacts = build(run)
    environment_record(run, prepared, source, repo, artifacts)
    if run.action in {"demo", "check"}:
        demo(run)
    if run.action == "check":
        first_failures(run)
    if run.action in {"recovery", "check"}:
        recovery(run)
    if run.action == "check":
        fresh_run(run)
        for group in (g1.t01, g1.t02, g1.t03, g1.t04, g1.t05, g1.t06, g1.t07, g1.t08, g1.t09, g1.t10):
            group(run)
        governance.finish(run)
    check_evidence(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["doctor", "demo", "recovery", "check"])
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 33))
    args = parser.parse_args()
    env = environment()
    if args.action == "doctor":
        report = inspect(env)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return int(bool(report["missing"]))
    with tempfile.TemporaryDirectory(prefix="BE 本地 ") as tmp:
        scratch = Path(tmp)
        env.update(TMP=tmp, TEMP=tmp)
        if args.action == "check":
            env.update(CARGO_TARGET_DIR=str(scratch / "target"))
        run = Evidence(args.action, args.jobs, env, scratch)
        try:
            accept(run)
        except (Exception, KeyboardInterrupt) as exc:
            run.problem = type(exc).__name__ + " " + scrub(str(exc), run.env)[:800]
            traceback.print_exc()
        finally:
            summarize(run)
        return 1 if run.problem else 0


if __name__ == "__main__":
    sys.exit(main())
