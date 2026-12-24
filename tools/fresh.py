"""Copy only repository inputs to an empty directory and rebuild the recovery path."""
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from harness import ROOT, canonical, checksum, fingerprint, json_file, load, need, snapshot_files


def sources():
    for p in sorted(ROOT.iterdir()):
        if p.is_file() and (p.suffix in {".md", ".toml", ".lock"} or p.name in {
                "LICENSE", "NOTICE", ".gitattributes", ".gitignore"}):
            yield p
    for part in (".github", "crates", "hosts", "plugins", "tools", "tests", "docs", "samples"):
        for p in sorted((ROOT / part).rglob("*")):
            if (p.is_file() and "__pycache__" not in p.parts and not p.is_symlink() and
                    p.suffix not in {".pdf", ".pyc"} and p.name != "BreakEngine-Foundation-Codex.md"):
                yield p


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): fingerprint(p) for p in sources()}


def fresh_run(run):
    start = len(run.commands)
    source = source_hashes()
    root = run.scratch / "副本 clean"
    root.mkdir()
    need(not list(root.iterdir()), "empty source destination")
    for rel, digest in source.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, path)
        need(fingerprint(path) == digest, "changed source copy")
    env = run.env.copy()
    env.update(CARGO_TARGET_DIR=str(root / "target"))
    need(not (root / "target").exists() and not (root / "evidence").exists(), "dirty rehearsal")
    cmd = [sys.executable, "-B", "tools/foundation.py", "recovery", "--offline", "--jobs", str(run.jobs)]
    r = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=900)
    if r.returncode:
        print(r.stderr.decode("utf8", "replace")[-1800:], file=sys.stderr)
    run.command("python -B tools/foundation.py recovery --offline --jobs " + str(run.jobs), r.returncode)
    outputs = list((root / "evidence").iterdir())
    need(len(outputs) == 1, "one independent recovery expected")
    evidence, = outputs
    result = load(evidence / "results.json")
    need(result["status"] == "pass" and [case["case"] for case in result["cases"]] ==
         ["M2.business", "M2.restart"], "reproduction cases")
    sums = (evidence / "SHA256SUMS").read_text("ascii").splitlines()
    need(sums and all(fingerprint(evidence / row[66:]) == row[:64] for row in sums), "reproduction checksums")
    first = next(c["actual"] for c in run.cases if c["case"] == "M2.business")
    observed = result["cases"][0]["actual"]
    need(first == observed, "fresh recovery behavior differs")
    destination = run.out / "fresh"
    shutil.copytree(evidence, destination)
    shutil.copytree(root / "checkpoints" / evidence.name, run.anchors / "fresh")
    report, proof = run.verify(destination / "recovery" / "bundle", "fresh",
                               run.anchors / "fresh" / "recovery.json", isolated=True)
    need(report["computed"]["tip"]["project"] != load(run.out / "recovery/bundle/state.json")["tip"]["project"],
         "same project reused")
    detail = destination / "rehearsal.json"
    json_file(detail, dict(empty_destination=True, new_build=True, source_sha256=checksum(canonical(source)),
                           copied_files=len(source), expected=first, observed=observed,
                           distinct_project=True, verified_sums=len(sums), exit=r.returncode))
    run.record("M2.clean-directory", first, observed, detail, proof, destination / "results.json", start=start)
