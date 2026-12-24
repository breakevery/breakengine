"""Black-box acceptance contracts fixed before the host was implemented."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.getenv("BE_BIN", Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")) / "debug"))
EXT = ".exe" if os.name == "nt" else ""
MANIFEST = ROOT / "plugins/ball/manifest.json"
R1 = json.loads((ROOT / "tests/fixtures/requests.jsonl").read_text("utf-8").splitlines()[0])


class FirstFailures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="BE 初测 ")
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "be-test-first"
        self.run_host("init-test")
        self.plan = self.run_host("plan")[-1]["plan"]

    def cmd(self, action, *args, binary="breakengine"):
        return [BIN / (binary + EXT), action, "--project", self.project,
                "--plugin", BIN / ("ball" + EXT), "--manifest", MANIFEST, *args]

    def run_host(self, action, *args, binary="breakengine", code=0, request=None):
        proc = subprocess.run(self.cmd(action, *args, binary=binary),
                              input="" if request is None else json.dumps(request) + "\n",
                              capture_output=True, encoding="utf-8", timeout=25)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        frames = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertTrue(frames)
        return frames

    def approve(self):
        self.run_host("approve-test", "--as", "deployment-owner", "--plan", self.plan)

    def unchanged(self):
        state = self.run_host("status")[-1]
        self.assertEqual((state["version"], state["state"]["speed"], state["event_count"]), (7, 1, 0))

    def test_invalid_input(self):
        self.approve()
        frames = self.run_host("run", request={**R1, "args": {**R1["args"], "speed": 0}})
        self.assertEqual([f["status"] for f in frames if f["kind"] == "receipt"], ["INVALID_INPUT"])
        self.assertFalse(any(f["kind"] == "dispatch" for f in frames))
        self.unchanged()

    def test_no_approval(self):
        frames = self.run_host("run", code=3, request=R1)
        self.assertEqual(frames[-1]["error"], "NO_APPROVAL")
        self.assertFalse(any(f["kind"] in {"spawn", "dispatch", "ready"} for f in frames))
        self.unchanged()

    def test_command_collision(self):
        manifest = json.loads(MANIFEST.read_text("utf-8"))
        manifest["plugins"].append({**manifest["plugins"][0], "id": "conflict.provider"})
        copy = self.project.parent / "duplicate.json"
        copy.write_text(json.dumps(manifest), "utf-8")
        cmd = self.cmd("plan")
        cmd[-1] = copy
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(proc.returncode, 3)
        error = json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(error["error"], "DUPLICATE_COMMAND")
        for part in ("example.ball", "conflict.provider", R1["command"]):
            self.assertIn(part, error["detail"])
        self.unchanged()

    def test_accept_unwritable(self):
        self.approve()
        frames = self.run_host("run", "--fault", "accept", binary="be-lab", code=4, request=R1)
        self.assertEqual(frames[-1]["error"], "AUDIT_UNAVAILABLE")
        self.assertFalse(any(f["kind"] in {"receipt", "dispatch"} for f in frames))
        self.unchanged()

    def test_interrupted_before_commit(self):
        self.approve()
        with subprocess.Popen(self.cmd("run", "--barrier", "staged"),
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, encoding="utf-8") as child:
            import threading
            timer = threading.Timer(25, child.kill)
            timer.start()
            try:
                child.stdin.write(json.dumps(R1) + "\n")
                child.stdin.flush()
                frames = []
                for line in child.stdout:
                    frames.append(json.loads(line))
                    if frames[-1]["kind"] == "barrier":
                        break
                self.assertEqual(frames[-1]["at"], "staged")
                self.assertEqual(sum(f["kind"] == "dispatch" for f in frames), 1)
                self.assertFalse(any(f["kind"] == "receipt" for f in frames))
            finally:
                child.kill()
                child.wait(timeout=10)
                timer.cancel()
        self.assertNotEqual(child.returncode, 0)
        recovery = self.run_host("recover")[-1]
        self.assertEqual([r["status"] for r in recovery["resolved"]], ["ABORT_LOCAL"])
        self.assertEqual(self.run_host("recover")[-1]["resolved"], [])
        self.unchanged()


if __name__ == "__main__":
    unittest.main(verbosity=2)
