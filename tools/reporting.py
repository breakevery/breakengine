"""Self-contained run summaries, command ledger and content checks."""
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys

from fresh import source_hashes
from harness import ROOT, VERIFY, canonical, checksum, fingerprint, json_file, load, need, snapshot_files

PLAN = load(ROOT / "tests/requirements.json")
STAGES = {name: [name + "." + x for x in axes] for name, axes in PLAN.items()}
TOTAL = [name for names in STAGES.values() for name in names]
need(len(TOTAL) == len(set(TOTAL)), "duplicate test requirement")


def required(action):
    if action == "check":
        return TOTAL
    if action == "demo":
        return ["M1.business"]
    if action == "recovery":
        return ["M2.business", "M2.restart"]
    raise ValueError("unknown acceptance scope")


def revision(env):
    git = shutil.which("git", path=env.get("PATH"))
    if not git or not (ROOT / ".git").exists():
        return {"head": None, "worktree": "source snapshot only"}

    def read(*args):
        r = subprocess.run([git, "-c", "core.quotepath=false", "--no-optional-locks", *args],
                           cwd=ROOT, env=env, capture_output=True, timeout=20)
        need(r.returncode == 0, "git provenance query failed")
        return r.stdout

    status = read("status", "--porcelain=v1", "-z", "-uall")
    return dict(head=read("rev-parse", "HEAD").decode("ascii").strip(),
                worktree="dirty" if status else "clean", status_sha256=checksum(status),
                diff_sha256=checksum(read("diff", "--no-ext-diff", "--binary", "HEAD", "--")))


def environment_record(run, prepared, hashes, repo, artifacts):
    proof = run.out / "sources.json"
    json_file(proof, hashes)
    json_file(run.out / "environment.json", dict(
        revision=repo, source_sha256=checksum(canonical(hashes)), source_count=len(hashes),
        source_index=proof.name, rust_lock=fingerprint(ROOT / "rust-toolchain.toml"),
        cargo_lock=fingerprint(ROOT / "Cargo.lock"), os=platform.platform(),
        target=prepared["supported_target"], tools=prepared["tools"], windows_probe=prepared["windows"],
        python=platform.python_version(),
        sqlite_observer=sqlite3.sqlite_version, verifier_sha256=fingerprint(VERIFY),
        artifacts=artifacts, parameters=dict(offline=True, locked=True, incremental=False,
        fresh_build=run.action == "check", jobs=run.jobs, profile="dev", action=run.action),
        commands=[c["command"] for c in run.commands if c["command"].startswith("cargo ")]))


def check_evidence(run):
    expected = required(run.action)
    actual = [c["case"] for c in run.cases]
    need(len(actual) == len(set(actual)) and sorted(actual) == sorted(expected),
         "missing or unexpected cases " + repr(sorted(set(actual) ^ set(expected))))
    need(all(c["exit"] == c["expected_exit"] for c in run.commands), "unexpected command result")
    for c in run.commands:
        if c["output"]:
            need((run.out / c["output"]).is_file(), "missing command output")
    for c in run.cases:
        need(c["status"] == "pass" and canonical(c["expected"]) == canonical(c["actual"]),
             "case mismatch " + c["case"])
        need(c["evidence"] and c["command_indices"] and c["exit_codes"] ==
             [run.commands[i]["exit"] for i in c["command_indices"]], "missing command proof " + c["case"])
        for p in c["evidence"]:
            path = (run.out / p).resolve()
            need(path.is_relative_to(run.out) and path.is_file() and path.stat().st_size,
                 "missing case proof " + p)
    for extra in ("environment.json", "sources.json"):
        need((run.out / extra).is_file(), "missing run manifest")
    need(source_hashes() == load(run.out / "sources.json"), "sources changed during acceptance")


def groups(payload):
    results = {c["case"]: c["status"] for c in payload["cases"]}
    selected = required(payload["action"])
    summary = {}
    for group, names in STAGES.items():
        scope = [name for name in names if name in selected]
        if not scope:
            continue
        missed = [name for name in scope if name not in results]
        failed = [name for name in scope if results.get(name) == "fail"]
        summary[group] = {"required": len(scope), "pass": len(scope) - len(missed) - len(failed),
                          "fail": len(failed), "not_run": len(missed),
                          "missing_cases": missed, "failed_cases": failed}
    return summary


def inline(value):
    return chr(96) + canonical(value).decode("utf8").replace("|", "&#124;").replace(chr(96), "&#96;") + chr(96)


def compact(values):
    if not values:
        return "-"
    if len(values) > 2 and values == list(range(values[0], values[-1] + 1)):
        return f"{values[0]}–{values[-1]}"
    return ", ".join(map(str, values))


def summary(payload, zh):
    def tr(en, cn):
        return cn if zh else en

    title = tr("BreakEngine engineering run", "BreakEngine 工程实测")
    linked = tr("[简体中文](summary.zh-CN.md)", "[English](summary.md)")
    rows = [f"# {title} · {payload['run_id']}", "", linked, "",
            f"**{payload['status'].upper()}** · {payload['action']} · {payload['start']} – {payload['finish']}", "",
            "[results.json](results.json) · [environment.json](environment.json) · [SHA256SUMS](SHA256SUMS)", "",
            tr("Only this command's scope is scored. A check pass is an engineering candidate. Approval is pending.",
               "仅统计当前命令覆盖的范围。完整检查通过表示达到工程候选，仍待负责人批准。"), ""]
    if payload["failure"]:
        rows += [inline(payload["failure"]), ""]
    rows += [tr("| Stage | Required | Passed | Failed | Not run |", "| 阶段 | 应测 | 通过 | 失败 | 未运行 |"),
             "|---|---:|---:|---:|---:|"]
    for key, group in payload["groups"].items():
        rows.append(f"| {key} | {group['required']} | {group['pass']} | {group['fail']} | {group['not_run']} |")
    if payload["milestones"]:
        rows += ["", inline(payload["milestones"])]
    if payload.get("recovery"):
        data = payload["recovery"]
        rows += ["", tr("## Recovery", "## 恢复"), "",
                 "[recovery.json](recovery/recovery.json) · [bundle](recovery/bundle/) · "
                 "[checkpoint](verify/recovery-anchored.json) · [internal](verify/recovery-internal.json)", "",
                 inline(data), "",
                 tr("The observer stored the checkpoint separately. File digests alone cannot establish the tail.",
                    "观察程序另存了检查点。仅凭包内文件摘要无法确认末端。")]
    rows += ["", tr("## Cases", "## 逐项结果"), "",
             tr("Command numbers refer to the table below. Each link is relative to this run.",
                "命令编号对应下方命令表。证据链接相对于本次运行目录。"), "",
             tr("| Case | Status | Expected | Observed | Commands | Evidence |",
                "| 用例 | 结果 | 期望 | 实际 | 命令 | 证据 |"), "|---|---|---|---|---|---|"]
    for c in payload["cases"]:
        references = " ".join(f"[{idx}]({path})" for idx, path in enumerate(c["evidence"], 1))
        rows.append(f"| {c['case']} | {c['status']} | {inline(c['expected'])} | {inline(c['actual'])} | "
                    f"{compact(c['command_indices'])} | {references} |")
    for name in payload["not_run"]:
        rows.append(f"| {name} | {tr('Not run', '未运行')} | – | – | – | – |")
    rows += ["", tr("## Commands and exit codes", "## 命令与退出码"), "",
             tr("Paths in angle brackets identify disposable inputs. Expected nonzero exits are checked diagnostics.",
                "尖括号内为临时路径的代称。预期非零退出码均须核实具体诊断。"), "",
             tr("| ID | Command | Expected | Exit | Output |", "| 编号 | 命令 | 期望 | 退出码 | 输出 |"),
             "|---:|---|---:|---:|---|"]
    for i, c in enumerate(payload["commands"]):
        link = f"[{c['output']}]({c['output']})" if c["output"] else "–"
        rows.append(f"| {i} | {chr(96)}{c['command']}{chr(96)} | {c['expected_exit']} | {c['exit']} | {link} |")
    return "\n".join(rows) + "\n"


def summarize(run):
    payload = dict(run_id=run.run_id, action=run.action, start=run.started,
                   finish=datetime.now(timezone.utc).isoformat(), failure=run.problem,
                   cases=run.cases, commands=run.commands, status="fail" if run.problem else "pass")
    payload["groups"] = groups(payload)
    payload["not_run"] = [name for g in payload["groups"].values() for name in g["missing_cases"]]
    payload["milestones"] = {}
    if run.action == "check":
        complete = True
        for stage, label in (("M0", "M0"), ("M1", "M1"), ("M2", "BE-001"), ("M3", "G1 candidate")):
            g = payload["groups"][stage]
            complete = complete and g["pass"] == g["required"] and (stage != "M3" or not run.problem)
            payload["milestones"][label] = "pass" if complete else "incomplete"
    if any(c["case"] == "M2.restart" and c["status"] == "pass" for c in run.cases):
        info = load(run.out / "verify/recovery-anchored.json")
        payload["recovery"] = dict(dispatches=load(run.out / "recovery/dispatches.json")["counts"],
            snapshot=info["computed"], checkpoint=info["checkpoint_coverage"], internal=info["internal"],
            unresolved=info["unresolved"], missing=info["missing_attachments"])
    json_file(run.out / "results.json", payload)
    for name, zh in [("summary.md", False), ("summary.zh-CN.md", True)]:
        with (run.out / name).open("x", encoding="utf8", newline="\n") as file:
            file.write(summary(payload, zh))
    sums = snapshot_files(run.out)
    path = run.out / "SHA256SUMS"
    with path.open("x", encoding="ascii", newline="\n") as file:
        file.writelines(f"{digest}  {name}\n" for name, digest in sums.items())
    recorded = {row[66:]: row[:64] for row in path.read_text("ascii").splitlines()}
    check = snapshot_files(run.out)
    del check["SHA256SUMS"]
    need(sums == recorded == check, "final export checksum mismatch")
    print(payload["status"].upper(), len(run.cases), "cases,", len(sums), "files,", run.out, flush=True)
