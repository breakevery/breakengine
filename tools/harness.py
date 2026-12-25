"""Offline process controller. No implementation code from the verifier is imported."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import ctypes
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
MANIFEST = ROOT / "plugins" / "ball" / "manifest.json"
VERIFY = ROOT / "tools" / "verify" / "main.py"
EXT = ".exe" if os.name == "nt" else ""
REQUESTS = [json.loads(line) for line in (FIX / "requests.jsonl").read_bytes().splitlines()]
R1, R2, R3 = REQUESTS
INITIAL = {"phase": "READY", "v": 0, "total_hits": 0, "x": 0, "speed": 1}
FINAL = {**INITIAL, "speed": 2}


def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def checksum(raw):
    return sha256(raw).hexdigest()


def fingerprint(path):
    return checksum(path.read_bytes())


def need(ok, reason):
    if not ok:
        raise AssertionError(reason)


def json_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        file.write("\n")


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(row) for row in path.read_bytes().splitlines()]


def trace(frames, kind):
    return [f for f in frames if f["kind"] == kind]


def chain(bundle):
    return [row["body"] for row in lines(bundle / "chain.jsonl")]


def action_names(rows, rid):
    return [row["phase"] for row in rows if row["request"] == rid]


def request_bytes(requests):
    return b"".join(canonical(item) + b"\n" for item in requests)


def raw_tip(project):
    """Independent observer reads durable bytes, before any copy is mutated."""
    with sqlite3.connect((project / "audit.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        row = db.execute("SELECT seq,raw FROM journal ORDER BY seq DESC LIMIT 1").fetchone()
        last = json.loads(row[1])
        need(last["body"]["seq"] == row[0] and last["hash"] == checksum(canonical(last["body"])),
             "independent checkpoint on inconsistent tip")
    db.close()
    return dict(project=last["body"]["project"], segment=1, seq=row[0], hash=last["hash"])


def snapshot_files(folder):
    return {p.relative_to(folder).as_posix(): fingerprint(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def scrub(s, env):
    for prefix, alias in ((env["CARGO_TARGET_DIR"], "<build>"), (env.get("CARGO_HOME"), "<cargo>"),
                          (env.get("RUSTUP_HOME"), "<rustup>"), (str(ROOT), "<source>"),
                          (str(Path.home()), "<home>"), (sys.executable, "python")):
        if prefix:
            s = s.replace(prefix, alias).replace(prefix.replace("\\", "/"), alias)
    return s


class Evidence:
    def __init__(self, action, jobs, env, scratch):
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
        self.out = ROOT / "evidence" / self.run_id
        self.anchors = ROOT / "checkpoints" / self.run_id
        self.out.mkdir(parents=True)
        self.anchors.mkdir(parents=True)
        self.jobs, self.env, self.action = jobs, env.copy(), action
        self.scratch = scratch
        self.bin = Path(self.env["CARGO_TARGET_DIR"]) / "debug"
        self.env.update(BE_BIN=str(self.bin), BE_ARCH_DIR=str(self.out / "architecture"),
                        BE_HOST_ONLY="synthetic-sentinel")
        self.cases, self.commands, self.projects = [], [], 0
        self.problem = None
        self.started = datetime.now(timezone.utc).isoformat()
        print("Evidence:", self.out.relative_to(ROOT).as_posix(), flush=True)

    def relative(self, path):
        return path.relative_to(self.out).as_posix()

    def record(self, label, expected, actual, *proof, start=None):
        case_id = label.split(".")[0]
        need(label not in {x["case"] for x in self.cases}, "duplicate case " + label)
        index = start if start is not None else max(0, len(self.commands) - 1)
        refs = [self.relative(p) for p in proof]
        exists = bool(refs) and all(p.is_file() for p in proof)
        ok = canonical(actual) == canonical(expected) and exists
        item = dict(id=case_id, case=label, expected=expected, actual=actual,
                    status="pass" if ok else "fail", evidence=refs,
                    command_indices=list(range(index, len(self.commands))),
                    exit_codes=[cmd["exit"] for cmd in self.commands[index:]])
        self.cases.append(item)
        print(item["status"].upper(), label, flush=True)
        need(ok, f"{label} expected {expected!r}, got {actual!r}, files present={exists}")

    def command(self, display, code, expected=0, artifact=None):
        self.commands.append(dict(command=display, exit=code, expected_exit=expected,
                                  output=self.relative(artifact) if artifact else None))
        need(code == expected, f"exit {code} expected {expected} for {display}")

    def new(self, folder, manifest=None, lab=False):
        self.projects += 1
        return Project(self, folder, manifest, lab)

    def checkpoint(self, project, name):
        path = self.anchors / (name + ".json")
        json_file(path, raw_tip(project.path))
        return path

    def verify(self, bundle, label, checkpoint=None, expected=0, vector=False, isolated=False):
        out = self.out / "verify" / (label + ".json")
        before = {bundle.name: fingerprint(bundle)} if vector else snapshot_files(bundle)
        script = VERIFY
        cwd = self.scratch
        target, anchor = bundle, checkpoint
        if isolated:
            cwd = self.scratch / ("verify-" + uuid.uuid4().hex[:8])
            cwd.mkdir()
            script = cwd / "main.py"
            shutil.copyfile(VERIFY, script)
            target = cwd / "bundle"
            shutil.copytree(bundle, target)
            if checkpoint:
                anchor = cwd / "outside.json"
                shutil.copyfile(checkpoint, anchor)
            need(set(p.name for p in cwd.iterdir()) <= {"main.py", "bundle", "outside.json"}, "dirty verifier")
        cmd = [sys.executable, "-I", "-B", script, "--vector" if vector else "--bundle", target]
        if anchor:
            cmd.extend(["--checkpoint", anchor])
        with read_only_copy(target, isolated, self.scratch) as locked:
            result = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=25,
                                    env=verifier_environment(self.env))
        report = json.loads(result.stdout)
        after = {bundle.name: fingerprint(bundle)} if vector else snapshot_files(target)
        need(before == after, "verifier changed input")
        if isolated:
            need(report["input_files_unchanged"] is True, "missing independent immutability check")
            need(fingerprint(script) == fingerprint(VERIFY) and
                 (not checkpoint or fingerprint(checkpoint) == fingerprint(anchor)), "changed isolated inputs")
            json_file(out.with_name(out.stem + "-custody.json"), dict(
                copied_verifier=fingerprint(script), host_present=False, plugin_present=False,
                denied_write_handles=locked, denied_file_creation=[".", "bundle"],
                inputs_before=before, inputs_after=after))
        json_file(out, report)
        display = "python -I -B tools/verify/main.py " + ("--vector " if vector else "--bundle ")
        display += bundle.relative_to(ROOT).as_posix()
        if checkpoint:
            display += " --checkpoint " + checkpoint.relative_to(ROOT).as_posix()
        self.command(display, result.returncode, expected, out)
        need(not result.stderr, "unexpected verifier diagnostic")
        if expected == 0:
            need(report["internal"] == "consistent" and not report["first_error"], "verifier verdict")
        else:
            need(report["internal"] != "consistent" and report["first_error"], "negative verifier verdict")
        return report, out


def verifier_environment(env):
    keys = {"SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "SYSTEMDRIVE"}
    return {k: v for k, v in env.items() if k.upper() in keys}


@contextmanager
def read_only_copy(folder, enabled, scratch):
    """Deny creation in the temporary directories and write/delete sharing on every file."""
    if not enabled:
        yield []
        return
    import msvcrt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                       ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    create.restype = ctypes.c_void_p
    base = folder.parent
    need(folder.name == "bundle" and base.name.startswith("verify-") and
         base.resolve().parent == scratch.resolve() and folder.resolve().parent == base.resolve(),
         "only disposable isolated copies may receive ACLs")
    handles, names, changed = [], [], []
    tool = Path(os.environ["SYSTEMROOT"]) / "System32/icacls.exe"

    def acl(directory, flag, rights):
        result = subprocess.run([tool, directory, flag, rights], capture_output=True, timeout=10)
        need(result.returncode == 0, "temporary copy ACL " + flag)

    try:
        for directory in (folder, base):
            acl(directory, "/deny", "*S-1-1-0:(WD,AD)")
            changed.append(directory)
            try:
                with (directory / "write-probe.tmp").open("xb"):
                    raise AssertionError("creation allowed in isolated directory")
            except PermissionError:
                pass
        for p in sorted([*folder.iterdir(), *(p for p in base.iterdir() if p != folder)]):
            need(p.is_file() and not p.is_symlink(), "unexpected verifier attachment")
            h = create(str(p), 0x80000000, 1, None, 3, 0x80, None)
            need(h != ctypes.c_void_p(-1).value, "cannot enforce read-only handle")
            handles.append(os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY), "rb"))
            try:
                with p.open("r+b"):
                    raise AssertionError("input was writable")
            except PermissionError:
                names.append(p.relative_to(base).as_posix())
        yield names
    finally:
        for handle in handles:
            handle.close()
        for directory in reversed(changed):
            acl(directory, "/remove:d", "*S-1-1-0")


class Watch:
    """Hold an OS handle so the process cannot be confused with a recycled PID."""
    def __init__(self, pid):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.OpenProcess.restype = ctypes.c_void_p
        self.handle = ctypes.c_void_p(self.api.OpenProcess(0x00101000, False, pid))
        need(self.handle.value, "open child for exit observation")

    def finish(self):
        try:
            need(self.api.WaitForSingleObject(self.handle, 5000) == 0, "orphaned plugin")
            code = ctypes.c_uint32()
            need(self.api.GetExitCodeProcess(self.handle, ctypes.byref(code)), "query plugin exit")
            return code.value
        finally:
            self.api.CloseHandle(self.handle)


class Project:
    def __init__(self, run, folder, manifest, lab):
        self.run = run
        self.path = run.scratch / f"be-test-{run.projects:03d}"
        self.out = run.out / folder
        self.out.mkdir(parents=True, exist_ok=True)
        self.lab = lab
        self.plugin = run.bin / ("ball" + EXT)
        self.manifest = MANIFEST
        self.serial = 0
        self.start = len(run.commands)
        if manifest is not None:
            self.manifest = self.out / "source-manifest.json"
            json_file(self.manifest, manifest)

    def cmd(self, op, args, lab):
        use_lab = self.lab if lab is None else lab
        cmd = [self.run.bin / (("be-lab" if use_lab else "breakengine") + EXT), op,
               "--project", self.path, "--manifest", self.manifest, "--plugin", self.plugin]
        if use_lab:
            cmd.extend(["--test-plugin", self.run.bin / ("fault-provider" + EXT)])
        return cmd + list(args)

    def save(self, cmd, source, stdout, code, expected, label=None):
        self.serial += 1
        path = self.out / (label or f"{self.serial:02d}-{cmd[1]}")
        path = path.with_suffix(".json")
        self.last = path
        frames = [json.loads(row) for row in stdout.splitlines()]
        display = [cmd[0].name, cmd[1]]
        for key, value in zip(cmd[2::2], cmd[3::2]):
            display.extend([key, ("<" + key[2:] + ">") if isinstance(value, Path) else str(value)])
        command = " ".join(display)
        json_file(path, dict(command=command, exit=code, expected_exit=expected, frames=frames,
                             stdin_sha256=checksum(source), observations=len(frames)))
        self.run.command(command, code, expected, path)
        need(frames, "missing structured output")
        if expected in {2, 3, 4, 5}:
            need(frames[-1]["kind"] == "error", "error boundary")
        return frames

    def call(self, op, *args, requests=(), data=None, expected=0, lab=None, label=None):
        source = data if data is not None else request_bytes(requests)
        cmd = self.cmd(op, args, lab)
        result = subprocess.run(cmd, cwd=self.run.scratch, input=source, capture_output=True,
                                timeout=35, env=self.run.env)
        if result.stderr:
            raise RuntimeError(scrub(result.stderr.decode("utf8", "replace")[:400], self.run.env))
        return self.save(cmd, source, result.stdout, result.returncode, expected, label)

    def prepare(self, approve=True, grant_options=()):
        created = self.call("init-test")[-1]
        need(created["kind"] == "created" and created["enabled"] is False, "unexpected default activation")
        self.plan = self.call("plan")[-1]
        need(self.plan["kind"] == "plan" and self.plan["plan"] == created["plan"] and
             self.plan["difference"] is None and self.plan["enabled"] is False, "preflight")
        json_file(self.out / "manifest.json", load(self.manifest))
        if approve:
            self.approve(*grant_options)
        return self

    def approve(self, *args):
        frame = self.call("approve-test", "--as", "deployment-owner", "--plan", self.plan["plan"], *args)[-1]
        grant = frame["authority"]
        need(grant["enabled"] and grant["issuer"] == "deployment-owner" and grant["plan"] == self.plan["plan"]
             and grant["artifacts"] == self.plan["lock"]["artifacts"] and grant["expires"] > grant["issued"],
             "grant binding")
        return grant

    def status(self):
        return self.call("status")[-1]

    def export(self, name="bundle"):
        folder = self.out / name
        snap = self.call("export", "--out", folder)[-1]
        need(snap == load(folder / "state.json") and snap["tip"] == raw_tip(self.path), "export mismatch")
        return folder

    def preserve(self, name):
        dest = self.out / name
        dest.mkdir()
        for part in ("audit.sqlite", "manifest.json", "project.lock.json", "writer.lease"):
            source = self.path / part
            shutil.copyfile(source, dest / part)
            need(fingerprint(source) == fingerprint(dest / part), "fault copy mismatch")
        return dest

    def interrupt(self, point, requests, *args, on_gate=None, label="interruption"):
        """No timing race. Only kill when the host explicitly blocks on the named barrier."""
        source = request_bytes(requests)
        cmd = self.cmd("run", ("--barrier", point, *args), None)
        watches = {}
        raw = []
        killed, timed_out = False, threading.Event()
        with subprocess.Popen(cmd, cwd=self.run.scratch, env=self.run.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            def expire():
                timed_out.set()
                process.kill()
            timer = threading.Timer(35, expire)
            timer.start()
            try:
                process.stdin.write(source)
                process.stdin.flush()
                gate = None
                for row in process.stdout:
                    raw.append(row)
                    frame = json.loads(row)
                    if frame["kind"] == "spawn":
                        watches[frame["pid"]] = Watch(frame["pid"])
                    if frame["kind"] == "barrier":
                        gate = frame
                        break
                need(gate and gate["at"] == point and process.poll() is None,
                     f"missing {point} barrier: {raw[-1:]!r}")
                tip = raw_tip(self.path)
                if on_gate is None:
                    killed = True
                    process.kill()
                else:
                    on_gate(gate)
                    process.stdin.write(b"go\n")
                    process.stdin.flush()
                    process.stdin.close()
                raw.extend(process.stdout.readlines())
                code = process.wait(timeout=10)
                need(not process.stderr.read(), "unexpected host stderr")
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                exits = {pid: w.finish() for pid, w in watches.items()}
        need(not timed_out.is_set() and watches, "controller timeout or no real plugin")
        need(all(v != 259 for v in exits.values()), "plugin is still active")
        frames = self.save(cmd, source, b"".join(raw), code, 1 if killed else 0, label)
        observation = dict(barrier=gate, confirmed_tip=tip, controller_killed=killed,
                           host_pid=process.pid, host_exit=code, plugin_exits=exits,
                           dispatches=trace(frames, "dispatch"), returns=trace(frames, "returned"))
        json_file(self.out / (label + "-observer.json"), observation)
        if killed:
            need(not trace(frames, "receipt"), "unconfirmed receipt")
        if point == "staged":
            returned = observation["returns"][-1]
            need(returned["op"] == "stage" and returned["request"] == gate["context"]["request"]
                 and gate["context"]["intent"] == tip["seq"]
                 and returned["result_hash"] == gate["context"]["result_hash"], "stage barrier proof")
        return frames, observation
