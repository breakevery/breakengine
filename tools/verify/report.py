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
    # Discover the transfer set from the trusted tree. Never let a report
    # choose which engine sources or lock files are worth comparing.
    names = {p.name for p in root.iterdir() if p.is_file() and (
        p.suffix in {".md", ".toml", ".lock"} or p.name in {"LICENSE", "NOTICE", ".gitattributes", ".gitignore"})}
    for part in (".github", "crates", "hosts", "plugins", "tools", "tests", "docs", "samples"):
        folder = root / part
        check(folder.is_dir() and direct(folder), "SOURCE_DIRECTORY")
        for p in files(folder):
            rel = p.relative_to(root)
            if ("__pycache__" not in rel.parts and rel.suffix not in {".pdf", ".pyc"}
                    and rel.name != "BreakEngine-Foundation-Codex.md"):
                names.add(rel.as_posix())
    check(names == index.keys(), "SOURCE_SET")
    for rel, expected in index.items():
        check(local(rel), "SOURCE_PATH")
        p = root
        for name in rel.split("/"):
            p = p / name
            check(direct(p), "SOURCE_INDIRECTION")
        check(p.is_file() and digest(p) == expected, "SOURCE_DIGEST")
    check("tests/requirements.json" in index, "SOURCE_PLAN")
    return load(root / "tests/requirements.json")


def verify_build(env, index, commands):
    for field, name in (("cargo_lock", "Cargo.lock"), ("rust_lock", "rust-toolchain.toml"),
                        ("verifier_sha256", "tools/verify/main.py")):
        check(name in index and index[name] == env[field], "SOURCE_BINDING")
    params = env["parameters"]
    jobs = params["jobs"]
    full = params["action"] == "check"
    check(params["offline"] is True and params["locked"] is True and params["incremental"] is False
          and params["fresh_build"] is full and type(jobs) is int and 1 <= jobs <= 32, "RUN_PARAMETERS")
    build = f"cargo build --workspace --locked --offline --jobs {jobs}"
    flags = f"--all-features --locked --offline --jobs {jobs}"
    required = ["cargo fmt --all -- --check", "cargo metadata --format-version 1 --all-features --locked --offline",
                build, f"cargo clippy --workspace --all-targets {flags} -- -D warnings",
                f"cargo test --workspace {flags}"] if full else [build]
    check(env["commands"] == required == [cmd["command"] for cmd in commands if cmd["command"].startswith("cargo ")]
          and [cmd["command"] for cmd in commands[:len(required)]] == required
          and all(cmd["exit"] == 0 for cmd in commands[:len(required)]), "BUILD_LEDGER")


def records(path):
    check(path.stat().st_size <= 32 * 1024 * 1024, "REPORT_LIMIT")
    return [json.loads(line, object_pairs_hook=unique) for line in path.read_bytes().splitlines()]


def frames(frames_in, kind):
    return [frame for frame in frames_in if frame["kind"] == kind]


def verify_primary(entries, run, env, cases, name):
    """Reconcile the primary measurements, independently of the claimed case verdict."""
    recovery = name == "recovery"
    prefix = name + "/"

    def read(filename):
        return load(entries[prefix + filename])

    inv = read("invocation.json")["frames"]
    receipts = records(entries[prefix + "bundle/receipts.jsonl"])
    rows = [row["body"] for row in records(entries[prefix + "bundle/chain.jsonl"])]
    state = read("bundle/state.json")
    observed = read("dispatches.json")
    requests = [receipt["request"] for receipt in receipts]
    check(len(set(requests)) == len(requests) == (3 if recovery else 2)
          and frames(inv, "receipt") == receipts[:2], "RECEIPT_OBSERVATION")
    interrupted = read("interruption.json")["frames"] if recovery else []
    sessions = (inv, interrupted) if recovery else (inv,)
    for session in sessions:
        spawned, = frames(session, "spawn")
        check(spawned["artifact"] == env["artifacts"]["ball.exe"]["sha256"]
              and all(d["pid"] == spawned["pid"] for d in frames(session, "dispatch")), "ARTIFACT_OBSERVATION")
    dispatch = frames(inv + interrupted, "dispatch")
    counts = [sum(d["request"] == request for d in dispatch) for request in requests]
    phases = [[row["phase"] for row in rows if row["request"] == request] for request in requests]
    positions = [r["audit_ref"] for r in receipts]
    check(sum(counts) == len(dispatch) and canonical(observed) == canonical(dict(
        requests=requests, counts=counts, observations=dispatch, phases=phases, terminal_positions=positions)),
        "DISPATCH_OBSERVATION")
    expected_counts = [1, 0, 1] if recovery else [1, 0]
    expected_phases = [["ACCEPT", "INTENT", "COMMIT"], ["ACCEPT", "DENY"], ["ACCEPT", "INTENT", "ABORT"]]
    snapshot = [state["version"], state["state"], state["event_count"], state["delivered"],
                len(state["pending"]), len(state["review"])]
    actual = dict(dispatches=counts, phases=phases, receipts=[r["status"] for r in receipts], snapshot=snapshot)
    expected = dict(dispatches=expected_counts, phases=expected_phases[:len(requests)],
                    receipts=["OK", "SCOPE_DENIED", "ABORT_LOCAL"][:len(requests)],
                    snapshot=[8, dict(phase="READY", speed=2, v=0, x=0, total_hits=0), 1, 1, 0, 0])
    case = "M2.business" if recovery else "M1.business"
    check(canonical(actual) == canonical(expected) == canonical(cases[case]), "BUSINESS_RESULT")
    for label, coverage in (("internal", "unknown"), ("anchored", [1, len(rows)])):
        verdict = load(entries[f"verify/{name}-{label}.json"])
        check(verdict["internal"] == "consistent" and verdict["business_replay"] == "recomputed"
              and verdict["checkpoint_coverage"] == coverage and verdict["computed"] == state
              and verdict["unresolved"] == verdict["missing_attachments"] == [], "VERDICT_MISMATCH")
    if not recovery:
        return

    record = read("recovery.json")
    observer = read("interruption-observer.json")
    first, second = [read(f"restart-{i}.json")["frames"][-1] for i in (1, 2)]
    before = read("pending-bundle/state.json")
    check(record["observation"] == observer and observer["controller_killed"] is True
          and observer["host_exit"] == read("interruption.json")["exit"] != 0
          and observer["dispatches"] == frames(interrupted, "dispatch")
          and observer["returns"] == frames(interrupted, "returned")
          and observer["barrier"] == interrupted[-1] and observer["barrier"]["at"] == "staged"
          and observer["barrier"]["context"]["request"] == record["request"] == requests[-1]
          and record["before"] == before and before["pending"] == requests[-1:]
          and observer["confirmed_tip"] == before["tip"] == first["before"], "INTERRUPTION_PROOF")
    check(record["stable"] is True and first == record["first"] and second == record["second"]
          and first["resolved"] == receipts[-1:] and second["resolved"] == []
          and first["redispatched"] == second["redispatched"] == 0
          and first["after"] == second["before"] == second["after"] == state["tip"]
          and first["snapshot"] == second["snapshot"] == state
          and canonical(cases["M2.restart"]) == canonical([1, 0, True, True, 0]), "RECOVERY_PROOF")
    check(run["recovery"] == dict(snapshot=state, dispatches=counts, checkpoint=[1, len(rows)],
                                  internal="consistent", unresolved=[], missing=[]), "RECOVERY_TOTAL")


def verify(folder, sources=None):
    entries = verify_manifest(folder)
    run = load(entries["results.json"])
    env = load(entries["environment.json"])
    index = load(entries["sources.json"])
    check(isinstance(index, dict) and env["source_index"] == "sources.json" and env["source_count"] == len(index)
          and all(local(k) and re.fullmatch("[0-9a-f]{64}", v) for k, v in index.items())
          and hashlib.sha256(canonical(index)).hexdigest() == env["source_sha256"], "SOURCE_INDEX")
    plan = source_check(index, sources) if sources else None
    check(run["status"] == "pass" and run["failure"] is None and run["not_run"] == [], "RUN_STATUS")
    check(run["action"] == env["parameters"]["action"], "ACTION")
    commands = run["commands"]
    for cmd in commands:
        check(type(cmd["exit"]) is int and type(cmd["expected_exit"]) is int
              and cmd["exit"] == cmd["expected_exit"] and isinstance(cmd["command"], str)
              and cmd["command"].strip(), "COMMAND_EXIT")
        check(cmd["output"] is None or cmd["output"] in entries, "COMMAND_PROOF")
    verify_build(env, index, commands)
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
        inventory = load(entries["workspace/inventory.json"])
        recorded = inventory["required"]
        check(cases[-1]["case"] == "M3.inventory" and inventory["evidence_checked"] is True
              and inventory["preceding"] == len(cases) - 1 and inventory["g1_cases"] == sum(
                  n for key, n in groups.items() if key.startswith("T"))
              and inventory["missing"] == inventory["duplicate"] == inventory["unexpected"] == []
              and canonical(load(entries["workspace/case-index.json"])) == canonical(
                  dict(cases=cases[:-1], commands=commands[:-1])), "CASE_INDEX")
        check(load(entries["workspace/executables.json"]) == env["artifacts"], "ARTIFACT_INDEX")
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
    by_name = {c["case"]: c["actual"] for c in cases}
    primary = ("demo", "recovery") if run["action"] == "check" else (run["action"],)
    for name in primary:
        verify_primary(entries, run, env, by_name, name)
    if run["action"] == "check":
        rehearsal = load(entries["fresh-rehearsal.json"])
        parent = load(entries["recovery/bundle/state.json"])
        other = load(entries["fresh/recovery/bundle/state.json"])
        check(rehearsal["source_sha256"] == env["source_sha256"] and rehearsal["exit"] == 0
              and rehearsal["copied_files"] == len(index) and rehearsal["verified_sums"] == fresh["files"]
              and all(rehearsal[k] is True for k in ("distinct_project", "new_build", "empty_destination"))
              and parent["tip"]["project"] != other["tip"]["project"]
              and rehearsal["observed"] == rehearsal["expected"] == by_name["M2.clean-directory"]
              == by_name["M2.business"], "FRESH_RESULT")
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
