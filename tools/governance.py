"""Check traceability, paired Markdown, offline CI and the complete evidence index."""
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from fresh import sources
from harness import FINAL, ROOT, canonical, checksum, fingerprint, json_file, load, need
from reporting import PLAN, TOTAL

CHARTER = "d9965816354eb347c8f6c0649a5effbb3d703afefcdd061672dadbd45c964dfe"
MAPPING = [(4, 5), (2, 12), (3,), (6,), (7, 14), (1, 8), (11,), (3, 12), (9, 12), (10,)]
LINKS = re.compile(r"\[[^]\n]*\]\(([^)\s]+)\)")
ANCHORS = re.compile(r'<a id="([^"]+)"></a>')
REQUIRED_DOCS = ["README", "AGENTS", "CONTRIBUTING", "SECURITY", "BREAKENGINE_CONTRACT",
                 "docs/README", "docs/history/README", "docs/adr/README", "docs/progress/BE-001",
                 "docs/progress/test-plan", "docs/architecture", "docs/development", "docs/protocol",
                 "docs/security-model", "docs/recovery", "docs/testing", "docs/dependencies", "docs/evidence",
                 "docs/review", "docs/changes", "tools/verify/README", "plugins/ball/README",
                 "samples/be-001/README", *[f"docs/adr/{n:04}" for n in range(1, 13)]]


def paired():
    docs = {p: p.read_text("utf8") for p in sources() if p.suffix == ".md"}
    anchors = {p: ANCHORS.findall(s) for p, s in docs.items()}
    paths = {}
    for p, text in docs.items():
        need(len(anchors[p]) == len(set(anchors[p])), "duplicate anchor " + p.name)
        peer = p.name.replace(".zh-CN.md", ".md") if p.name.endswith(".zh-CN.md") else p.stem + ".zh-CN.md"
        need(p.with_name(peer) in docs and f"]({peer})" in text and len(text) > 100, "unpaired " + p.name)
        if p.name.endswith(".zh-CN.md"):
            need(re.search("[\u4e00-\u9fff]", text), "missing Chinese text " + p.name)
        paths[p] = set()
        for href in LINKS.findall(text):
            if href.startswith("https://"):
                continue
            file, _, anchor = href.partition("#")
            target = (p.parent / file).resolve() if file else p
            need(target.is_relative_to(ROOT) and target.exists(), f"{p.name} broken link {href}")
            need(not anchor or anchor in anchors.get(target, []), f"{p.name} missing anchor {href}")
            paths[p].add(target)
    for suffix in (".md", ".zh-CN.md"):
        index = ROOT / ("docs/README" + suffix)
        for prefix in REQUIRED_DOCS:
            target = ROOT / (prefix + suffix)
            need(target in docs, "document required " + prefix)
        for p in docs:
            if p != index and (p.name.endswith(".zh-CN.md") == (suffix == ".zh-CN.md")):
                need(p in paths[index], "uncatalogued " + p.relative_to(ROOT).as_posix())
        contract = ROOT / ("BREAKENGINE_CONTRACT" + suffix)
        need(CHARTER in docs[contract], "Charter provenance")
        ids = re.findall(r"^\| (K\d+) \|", docs[contract], re.M)
        need(ids == [f"K{i:02}" for i in range(1, 11)], "contract order or duplicate")
        tests = ROOT / ("docs/testing" + suffix)
        need(anchors[tests] == [f"t{i:02}" for i in range(1, 21)], "test anchors")
        for tag, required in PLAN.items():
            if tag.startswith("T"):
                section = docs[tests].split(f'### {tag} · ', 1)[1].split('<a id=', 1)[0]
                need(all(chr(96) + case + chr(96) in section for case in required),
                     "unmapped case in " + tag)
        for number, refs in enumerate(MAPPING, 1):
            row, = [s for s in docs[contract].splitlines() if s.startswith(f"| K{number:02} |")]
            for ref in refs:
                need(f"[T{ref:02}](docs/testing{suffix}#t{ref:02})" in row, "test reference " + row[:6])
        adr_index = ROOT / ("docs/adr/README" + suffix)
        for i in range(1, 13):
            adr = ROOT / (f"docs/adr/{i:04}" + suffix)
            need(adr in paths[adr_index] and f"ADR {i:04}" in docs[adr].splitlines()[0], "ADR indexing")
            names = ("Approver", "Approval date") if suffix == ".md" else ("批准人", "批准日期")
            need(all(f"| {label} | |" in docs[adr] for label in names), "unverified approval " + adr.name)
    ci = (ROOT / ".github/workflows/foundation.yml").read_text("utf8")
    need("contents: read" in ci and "check --offline --jobs 2" in ci and
         "cargo fetch --locked" in ci and "persist-credentials: false" in ci and
         not re.search(r"pull_request_target|cargo publish|gh release|git push|continue-on-error", ci),
         "inconsistent CI")
    need([t for t in PLAN if t.startswith("T")] == [f"T{n:02}" for n in range(1, 11)], "G1 checklist")
    return dict(pairs=len(docs)//2, links=sum(len(v) for v in paths.values()),
                invariants=10, test_anchors=20, pending_adrs=12, charter_sha256=CHARTER,
                required=[p.relative_to(ROOT).as_posix() for p in sorted(docs)])


def privacy(out):
    patterns = [rb"(?i)[a-z]:[\\/]+(?:users|documents and settings)[\\/]+",
                rb"gh[pours]_[a-zA-Z0-9]{22,}", rb"github_pat_[a-zA-Z0-9_]{20,}",
                rb"-----BEGIN [A-Z ]*PRIVATE KEY-----", rb"(?i)authorization:\s*bearer\s+\S{10,}"]
    examined = Counter()
    errors = []
    for group, paths in (("source", sources()), ("evidence", out.rglob("*")),
                         ("checkpoints", (ROOT / "checkpoints" / out.name).rglob("*"))):
        for p in paths:
            if not p.is_file():
                continue
            examined[group] += 1
            raw = p.read_bytes()
            if any(re.search(pattern, raw) for pattern in patterns) or (
                    (group != "source" or p.is_relative_to(ROOT / "samples")) and
                    (b"SYNTHETIC_NEVER_LOG_THIS" in raw or b"synthetic-sentinel" in raw)):
                errors.append(p.relative_to(ROOT).as_posix())
    need(not errors, "privacy pattern matched " + repr(errors[:5]))
    need(all(examined[x] > 0 for x in ("source", "evidence", "checkpoints")), "incomplete privacy scan")
    return dict(scanned=dict(examined), flagged=errors, rule_count=len(patterns),
                scope="pattern scan plus synthetic leak sentinels, prior to final summaries")


def inventory(out):
    index = load(out / "workspace/case-index.json")
    expected = [name for name in TOTAL if name != "M3.inventory"]
    observed = [c["case"] for c in index["cases"]]
    need(sorted(observed) == sorted(expected), "unrun, repeated or unexpected case")
    for c in index["cases"]:
        need(c["status"] == "pass" and canonical(c["expected"]) == canonical(c["actual"]) and
             c["command_indices"] and c["evidence"], "case result " + c["case"])
        need([index["commands"][i]["exit"] for i in c["command_indices"]] == c["exit_codes"],
             "command mismatch " + c["case"])
        for ref in c["evidence"]:
            p = (out / ref).resolve()
            need(p.is_relative_to(out) and p.is_file() and p.stat().st_size > 0, "missing proof " + ref)
    need(all(c["exit"] == c["expected_exit"] for c in index["commands"]), "unverified exit")
    return dict(g1_cases=sum(name.startswith("T") for name in observed), preceding=len(observed),
                missing=[], unexpected=[], duplicate=[], evidence_checked=True, required=PLAN)


def rewrite_report_file(folder, name, data):
    """Change a single test copy and refresh its exact checksum row."""
    path = folder / name
    sums = folder / "SHA256SUMS"
    old = f"{fingerprint(path)}  {name}\n".encode("ascii")
    lines = sums.read_bytes().splitlines(keepends=True)
    need(lines.count(old) == 1, "ambiguous transfer fixture")
    path.write_bytes(canonical(data))
    lines[lines.index(old)] = f"{fingerprint(path)}  {name}\n".encode("ascii")
    sums.write_bytes(b"".join(lines))


def report_cases(run):
    """Use copies of the genuine second recovery. Do not mutate the original."""
    start = len(run.commands)
    source = run.out / "fresh"
    observed, expected, proofs = [], [], []
    for label, reason in (("original", None), ("missing", "FILE_SET"), ("extra", "FILE_SET"),
                          ("changed", "FILE_DIGEST"), ("repeated", "DUPLICATE_SUM"),
                          ("unsafe", "BAD_PATH_OR_DIGEST"), ("rehashed", "CASE_RESULT"),
                          ("missing-source", "SOURCE_SET"), ("lock", "SOURCE_BINDING"),
                          ("online", "RUN_PARAMETERS"), ("empty-command", "COMMAND_EXIT"),
                          ("wrong-build", "BUILD_LEDGER"), ("dispatch-drift", "BUSINESS_RESULT"),
                          ("observer", "DISPATCH_OBSERVATION"), ("restart", "RECOVERY_PROOF")):
        local = run.scratch / ("report-" + label)
        shutil.copytree(source, local)
        sums = local / "SHA256SUMS"
        if label == "missing":
            (local / "summary.md").unlink()
        elif label == "extra":
            (local / "extra.txt").write_bytes(b"unexpected")
        elif label == "changed":
            (local / "summary.md").write_bytes(b"changed")
        elif label == "repeated":
            with sums.open("ab") as file:
                file.write(sums.read_bytes().splitlines(keepends=True)[0])
        elif label == "unsafe":
            with sums.open("ab") as file:
                file.write(b"0" * 64 + b"  ../outside.txt\n")
        elif label in {"missing-source", "lock", "online"}:
            env = load(local / "environment.json")
            if label == "missing-source":
                index = load(local / "sources.json")
                del index["crates/core/src/bus.rs"]
                env.update(source_count=len(index), source_sha256=checksum(canonical(index)))
                rewrite_report_file(local, "sources.json", index)
            elif label == "lock":
                env["cargo_lock"] = "0" * 64
            else:
                env["parameters"]["offline"] = False
            rewrite_report_file(local, "environment.json", env)
        elif label in {"rehashed", "dispatch-drift", "empty-command", "wrong-build"}:
            data = load(local / "results.json")
            if label in {"rehashed", "dispatch-drift"}:
                data["cases"][0]["actual"]["dispatches"] = [1, 1, 1]
                if label == "dispatch-drift":
                    data["cases"][0]["expected"]["dispatches"] = [1, 1, 1]
            else:
                data["commands"][0]["command"] = " " if label == "empty-command" else "cargo build"
            rewrite_report_file(local, "results.json", data)
        elif label == "observer":
            data = load(local / "recovery/dispatches.json")
            data["observations"][0]["request"] = data["requests"][1]
            rewrite_report_file(local, "recovery/dispatches.json", data)
        elif label == "restart":
            data = load(local / "recovery/restart-2.json")
            data["frames"][-1]["redispatched"] = 1
            rewrite_report_file(local, "recovery/restart-2.json", data)
        cmd = [sys.executable, "-I", "-B", "tools/verify/report.py", "--run", local, "--sources", ROOT]
        r = subprocess.run(cmd, cwd=ROOT, env=run.env, capture_output=True, timeout=60)
        report = json.loads(r.stdout)
        path = run.out / "workspace" / ("report-" + label + ".json")
        json_file(path, report)
        code = 1 if reason else 0
        run.command(f"python -I -B tools/verify/report.py --run <report-{label}> --sources .",
                    r.returncode, code, path)
        need(not r.stderr, "report reader wrote unexpected diagnostics")
        if reason is None:
            need(report["action"] == "recovery" and report["cases"] == 2
                 and report["compared_source"] and report["checkpoint_coverage"] == "unknown",
                 "report inference exceeded its evidence")
        expected.append(["failed" if reason else "consistent", reason])
        observed.append([report["status"], report.get("error")])
        proofs.append(path)
    run.record("M3.report-reader", expected, observed, *proofs, start=start)


def finish(run):
    from quality import execute
    proof, path = run.verify(ROOT / "samples/be-001/bundle", "public-sample", isolated=True)
    run.record("M3.public-sample", [25, 8, FINAL, "unknown", [], []],
               [proof["records_checked"], proof["computed"]["version"], proof["computed"]["state"],
                proof["tail_coverage"], proof["unresolved"], proof["missing_attachments"]], path)
    report_cases(run)
    for name in ("governance", "privacy", "inventory"):
        if name == "inventory":
            json_file(run.out / "workspace/case-index.json", dict(cases=run.cases, commands=run.commands))
        arg = run.out.relative_to(ROOT).as_posix()
        result = execute(run, [sys.executable, "-B", "tools/governance.py", name, arg],
                         f"python -B tools/governance.py {name} {arg}")
        report = json.loads(result.stdout)
        path = run.out / "workspace" / (name + ".json")
        json_file(path, report)
        if name == "governance":
            expected = [10, 20, 12, True]
            actual = [report["invariants"], report["test_anchors"], report["pending_adrs"],
                      report["pairs"] >= len(REQUIRED_DOCS)]
        elif name == "privacy":
            expected, actual = [[], True], [report["flagged"], all(report["scanned"].values())]
        else:
            expected = [sum(len(v) for k, v in PLAN.items() if k.startswith("T")), len(TOTAL)-1, [], [], []]
            actual = [report[k] for k in ("g1_cases", "preceding", "missing", "unexpected", "duplicate")]
        run.record("M3." + name, expected, actual, path)


if __name__ == "__main__":
    mode, location = sys.argv[1:]
    folder = (ROOT / location).resolve()
    need(folder.parent == ROOT / "evidence" and folder.is_dir(), "bad run location")
    task = {"governance": lambda _: paired(), "privacy": privacy, "inventory": inventory}[mode]
    print(json.dumps(task(folder), sort_keys=True))
