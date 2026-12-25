"""Offline workspace checks. Every result has a command, a postcondition and a file."""
import json
from pathlib import Path
import re
import subprocess
import sys

from harness import EXT, FIX, ROOT, checksum, fingerprint, json_file, load, need, scrub
import licenses

RUST_CASES = {
    "actual_ids_and_paths", "disguised_identity_and_custom_build_are_rejected",
    "rejects_direct_resolved_path", "rejects_indirect_resolved_path",
    "build_dev_optional_and_target_edges", "platform_bypasses_are_separate_from_graph",
    "immutable_d1_vector", "independent_g1_vector", "unambiguous_wire_values",
    "logical_steps_and_seeded_streams_are_explicit",
    "private_fixture_denied_and_child_reaped", "timeout_is_enforced",
    "tests::bounded_before_allocation", "tests::configuration_is_only_a_patch",
}
FIRST_CASES = {"test_invalid_input", "test_no_approval", "test_command_collision",
               "test_accept_unwritable", "test_interrupted_before_commit"}
PROGRAMS = ("ball", "breakengine", "be-lab", "fault-provider")
METADATA = ["cargo", "metadata", "--format-version", "1", "--all-features", "--locked", "--offline"]


def execute(run, cmd, label=None):
    name = label or " ".join(cmd)
    print("+", name, flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=run.env, capture_output=True, timeout=900)
    if r.returncode:
        error = (r.stdout + r.stderr).decode("utf-8", "replace")
        print(scrub(error, run.env)[-3200:], file=sys.stderr)
    run.command(name, r.returncode)
    return r


def build(run):
    cmd = ["cargo", "build", "--workspace", "--locked", "--offline", "--jobs", str(run.jobs)]
    execute(run, cmd)
    result = {}
    for prog in PROGRAMS:
        file = run.bin / (prog + EXT)
        need(file.is_file() and file.stat().st_size > 0, "executable missing " + prog)
        result[file.name] = dict(bytes=file.stat().st_size, sha256=fingerprint(file))
    return result


def graph(meta):
    names = {p["id"]: p["name"] + "@" + p["version"] for p in meta["packages"]}
    need(len(names) == len(set(names.values())), "ambiguous package version")
    members = {names[p["id"]]: Path(p["manifest_path"]).relative_to(ROOT).as_posix()
               for p in meta["packages"] if p["source"] is None}
    nodes = {names[n["id"]]: sorted(names[d] for d in n["dependencies"])
             for n in meta["resolve"]["nodes"]}
    need(sorted(members) == sorted(names[i] for i in meta["workspace_members"]), "workspace mismatch")
    need(set(nodes) == set(names.values()), "unresolved packages")
    return dict(members=members, edges=nodes)


def architecture(run, folder, start):
    cases = {k: "K10 forbidden: breakengine-core -> forbidden"
             for k in ["direct", "dev", "optional", "build", "target"]}
    cases.update(indirect="K10 forbidden: breakengine-core -> host-api -> forbidden",
                 impostor="K10 different package ID: breakengine-core -> host-api")
    cases["custom-build"] = "K10 build script or proc macro: breakengine-core -> host-api"
    observed = {}
    direct = folder / "resolved.json"
    isolated = folder / "isolation.json"
    need(load(direct) == dict(metadata_exit=0, paths=["breakengine-core", "breakengine-core -> host-api"],
                              external_allowlist=[]), "K10 positive graph")
    need(load(isolated) == dict(windows_access_denied=dict(read=5, write=5, local=5, environment=True),
                                reaped_exit=125), "isolation diagnostic")
    files = []
    for key in cases:
        p = folder / (key + ".json")
        item = load(p)
        need(item["metadata_exit"] == 0 and item["injected"], "graph could not be resolved " + key)
        observed[key] = item["diagnostic"]
        files.append(p)
    run.record("M0.architecture", cases, observed, direct, isolated, *files, start=start)


def workspace(run):
    folder = run.out / "architecture"
    report = run.out / "workspace"
    fmt = execute(run, ["cargo", "fmt", "--all", "--", "--check"])
    path = report / "fmt.json"
    json_file(path, {"exit": fmt.returncode, "diff_bytes": len(fmt.stdout)})
    run.record("M0.fmt", [0, 0], [fmt.returncode, len(fmt.stdout)], path)
    meta = json.loads(execute(run, METADATA).stdout)
    resolved = graph(meta)
    path = folder / "graph.json"
    json_file(path, resolved)
    run.record("M0.metadata", ["crates/core/Cargo.toml", "crates/host-api/Cargo.toml",
                               "hosts/cli/Cargo.toml", "plugins/ball/Cargo.toml",
                               "tools/contract-tests/Cargo.toml"], sorted(resolved["members"].values()), path)
    inventory = licenses.audit(meta)
    path = folder / "licenses.json"
    json_file(path, inventory)
    run.record("M0.licenses", [len(meta["packages"]) - 5, [], True],
               [len(inventory["packages"]), inventory["kernel_registry_allowlist"],
                bool(inventory["supplemental"]["sqlite"]["sha256"])], path)
    need(not run.bin.exists(), "check requires a clean build destination")
    artifacts = build(run)
    path = report / "executables.json"
    json_file(path, artifacts)
    run.record("M0.build", sorted(k + EXT for k in PROGRAMS), sorted(artifacts), path)
    options = ["--all-features", "--locked", "--offline", "--jobs", str(run.jobs)]
    lint = execute(run, ["cargo", "clippy", "--workspace", "--all-targets", *options, "--", "-D", "warnings"])
    path = report / "clippy.json"
    json_file(path, dict(exit=lint.returncode, flags=["--all-targets", "--all-features", "-D", "warnings"]))
    run.record("M0.clippy", 0, lint.returncode, path)
    start = len(run.commands)
    test = execute(run, ["cargo", "test", "--workspace", *options])
    log = test.stdout.decode("utf8").replace("\r\n", "\n")
    names = re.findall(r"^test ([^ ]+) \.\.\. ok$", log, re.M)
    totals = re.findall(r"^test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored; "
                        r"(\d+) measured; (\d+) filtered out;", log, re.M)
    need(totals and all(set(row[1:]) == {"0"} for row in totals)
         and sum(int(row[0]) for row in totals) == len(names), "Cargo filtered, ignored or unaccounted tests")
    need(not re.search(r"^test .* \.\.\. (?!ok$)", log, re.M), "unknown Cargo test disposition")
    path = report / "tests.json"
    json_file(path, dict(names=sorted(names), summary=totals, required=sorted(RUST_CASES)))
    run.record("M0.workspace-tests", sorted(RUST_CASES), sorted(RUST_CASES.intersection(names)), path)
    architecture(run, folder, start)
    start = len(run.commands)
    py = execute(run, [sys.executable, "-B", "tools/vectors.py"], "python -B tools/vectors.py")
    encoded = execute(run, [run.bin / ("breakengine" + EXT), "vector-d1"], "breakengine vector-d1")
    actual = encoded.stdout
    expected = (FIX / "audit_0001.bin").read_bytes()
    need(b"BEA-d1 279" in py.stdout and b"BEA-g1-exp1" in py.stdout and actual == expected, "encoder drift")
    path = report / "vectors.json"
    json_file(path, dict(independent=py.stdout.decode("ascii").splitlines(), cli_digest=checksum(actual),
                         fixture_digests={f.name: fingerprint(f) for f in sorted(FIX.iterdir()) if f.is_file()}))
    run.record("M0.vectors", [279, checksum(expected)], [len(actual), checksum(actual)], path, start=start)
    return artifacts


def first_failures(run):
    test = execute(run, [sys.executable, "-B", "tests/first_failures.py"], "python -B tests/first_failures.py")
    log = test.stderr.decode("utf8").replace("\r\n", "\n")
    matches = re.findall(r"^(test_\w+) \(.*?\) \.\.\. ok$", log, re.M)
    need(re.search(r"^Ran 5 tests? in .+s\s+OK\s*$", log, re.M), "regression discovery or skip")
    path = run.out / "workspace" / "first-failures.json"
    json_file(path, dict(tests=matches, original="docs/progress/BE-001.md", exit=test.returncode))
    run.record("M1.red-regressions", sorted(FIRST_CASES), sorted(matches), path)
