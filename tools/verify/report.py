"""Offline audit of a transferred BreakEngine run. No repository imports or commands."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys


def check(test, reason):
    if not test:
        raise ValueError(reason)


def unique(items):
    data = dict(items)
    check(len(items) == len(data), "DUPLICATE_KEY")
    return data


def load(path):
    check(path.stat().st_size <= 32 * 1024 * 1024, "REPORT_LIMIT")
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf8")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def direct(path):
    # Windows reparse points include junctions on Python versions before 3.12.
    return not path.is_symlink() and not (getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def local(path):
    return (re.fullmatch(r"[A-Za-z0-9_./-]+", path) and
            not any(component in ("", ".", "..") for component in path.split("/")))


def files(folder):
    for p in folder.iterdir():
        check(direct(p), "INDIRECT_PATH")
        if p.is_dir():
            yield from files(p)
        else:
            check(p.is_file(), "SPECIAL_FILE")
            yield p


def verify_manifest(folder):
    check(folder.is_dir() and direct(folder), "RUN_DIRECTORY")
    entries = {p.relative_to(folder).as_posix(): p for p in files(folder)}
    sums = entries.pop("SHA256SUMS", None)
    check(sums and sums.stat().st_size <= 4 * 1024 * 1024, "SUMS_MISSING")
    listed = {}
    for row in sums.read_text("ascii").splitlines():
        name = row[66:]
        check(re.fullmatch(r"[0-9a-f]{64}  ", row[:66]) and local(name), "BAD_PATH_OR_DIGEST")
        check(name not in listed, "DUPLICATE_SUM")
        listed[name] = row[:64]
    check(entries.keys() == listed.keys(), "FILE_SET")
    for name, p in entries.items():
        check(digest(p) == listed[name], "FILE_DIGEST")
    for name in ("environment.json", "sources.json", "results.json", "summary.md", "summary.zh-CN.md"):
        check(name in entries, "MISSING_REPORT")
    return entries


def source_check(index, root):
    check(root.is_dir() and direct(root), "SOURCE_ROOT")
    for rel, expected in index.items():
        check(local(rel), "SOURCE_PATH")
        p = root
        for name in rel.split("/"):
            p = p / name
            check(direct(p), "SOURCE_INDIRECTION")
        check(p.is_file() and digest(p) == expected, "SOURCE_DIGEST")
    check("tests/requirements.json" in index, "SOURCE_PLAN")
    return load(root / "tests/requirements.json")


def verify(folder, sources=None):
    entries = verify_manifest(folder)
    run = load(entries["results.json"])
    env = load(entries["environment.json"])
    index = load(entries["sources.json"])
    check(isinstance(index, dict) and env["source_count"] == len(index)
          and hashlib.sha256(canonical(index)).hexdigest() == env["source_sha256"], "SOURCE_INDEX")
    plan = source_check(index, sources) if sources else None
    check(run["status"] == "pass" and run["failure"] is None and run["not_run"] == [], "RUN_STATUS")
    check(run["action"] == env["parameters"]["action"], "ACTION")
    commands = run["commands"]
    for cmd in commands:
        check(type(cmd["exit"]) is int and type(cmd["expected_exit"]) is int
              and cmd["exit"] == cmd["expected_exit"] and cmd["command"], "COMMAND_EXIT")
        check(cmd["output"] is None or cmd["output"] in entries, "COMMAND_PROOF")
    cases = run["cases"]
    for case in cases:
        check(case["status"] == "pass" and canonical(case["actual"]) == canonical(case["expected"])
              and case["case"].split(".", 1)[0] == case["id"], "CASE_RESULT")
        check(case["evidence"] and all(p in entries and entries[p].stat().st_size > 0
                                      for p in case["evidence"]), "CASE_PROOF")
        ids = case["command_indices"]
        check(ids and all(type(i) is int and 0 <= i < len(commands) for i in ids)
              and [commands[i]["exit"] for i in ids] == case["exit_codes"], "CASE_COMMAND")
    actual = [c["case"] for c in cases]
    check(actual and len(actual) == len(set(actual)), "DUPLICATE_CASE")
    groups = Counter(c["id"] for c in cases)
    check(groups.keys() == run["groups"].keys(), "GROUPS")
    for key, n in groups.items():
        group = run["groups"][key]
        check(group["pass"] == group["required"] == n and group["fail"] == group["not_run"] == 0
              and not group["missing_cases"] and not group["failed_cases"], "GROUP_COUNT")
    if run["action"] == "check":
        check(run["milestones"] == dict.fromkeys(("M0", "M1", "BE-001", "G1 candidate"), "pass"), "MILESTONES")
        check("workspace/inventory.json" in entries and "fresh/SHA256SUMS" in entries, "INVENTORY")
        recorded = load(entries["workspace/inventory.json"])["required"]
        check(plan is None or recorded == plan, "REQUIREMENTS_DRIFT")
        expected = [k + "." + v for k, values in recorded.items() for v in values]
        check(set(recorded) == {"M0", "M1", "M2", "M3", *(f"T{n:02}" for n in range(1, 11))}, "STAGE_SET")
        check("fresh/results.json" in entries and load(entries["fresh/results.json"])["action"] == "recovery",
              "FRESH_ACTION")
        fresh = verify(folder / "fresh", sources)
        check(fresh["source_sha256"] == env["source_sha256"] and fresh["run_id"] != run["run_id"], "FRESH_SOURCE")
    elif run["action"] == "demo":
        expected = ["M1.business"]
    elif run["action"] == "recovery":
        expected = ["M2.business", "M2.restart"]
    else:
        raise ValueError("UNKNOWN_ACTION")
    check(sorted(expected) == sorted(actual), "CASE_SET")
    return dict(status="consistent", action=run["action"], run_id=run["run_id"], files=len(entries),
                source_sha256=env["source_sha256"], compared_source=bool(sources),
                cases=len(cases), commands=len(commands), groups=groups,
                checkpoint_coverage="unknown", external_authenticity="unknown")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--run", required=True, type=Path)
    args.add_argument("--sources", type=Path)
    options = args.parse_args()
    try:
        print(json.dumps(verify(options.run, options.sources), sort_keys=True))
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, OverflowError,
            RecursionError) as error:
        code = str(error)
        print(json.dumps({"status": "failed", "error": code if re.fullmatch("[A-Z_]+", code) else "MALFORMED"}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
