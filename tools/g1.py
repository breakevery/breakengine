"""G1 contract scenarios. Use real processes unless an injection is explicitly named."""
from copy import deepcopy
from pathlib import Path
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from harness import (
    FIX, FINAL, INITIAL, MANIFEST, R1, R2, R3, ROOT, action_names, canonical,
    chain, checksum, fingerprint, json_file, lines, load, need, raw_tip, request_bytes,
    snapshot_files, trace,
)
from scenarios import snapshot

COMMAND = R1["command"]
TARGET = R1["args"]["target"]
NEW = [7, INITIAL, 0, 0, 0, 0]
DONE = [8, FINAL, 1, 1, 0, 0]


def extra(name, required=True, simulated=False):
    identity = "test." + name
    desc = deepcopy(load(MANIFEST)["plugins"][0])
    desc.update(id=identity, required=required)
    desc["commands"][0].update(name=identity + ".call@1", effect="simulated" if simulated else "local")
    return desc


def with_providers(*plugins):
    manifest = load(MANIFEST)
    manifest["plugins"].extend(plugins)
    return manifest


def invocation(name, key="test-input-01", version=7, speed=2):
    return dict(command="test." + name + ".call@1", key=key, expected_version=version,
                args={"target": TARGET, "speed": speed})


def checked(p, name, directory="bundle"):
    bundle = p.export(directory)
    anchor = p.run.checkpoint(p, name)
    verdict, report = p.run.verify(bundle, name, anchor)
    need(verdict["computed"] == load(bundle / "state.json"), "independent projection")
    return bundle, chain(bundle), report


def error_of(frames):
    need(frames[-1]["kind"] == "error", "expected a fatal diagnostic")
    return frames[-1]["error"]


def receipts(frames):
    return [f["status"] for f in trace(frames, "receipt")]


def count(frames, rid=None):
    return sum(1 for f in trace(frames, "dispatch") if rid is None or rid == f["request"])


def t01(run):
    p = run.new("T01/registry").prepare()
    initial = p.manifest
    manifests = {}
    duplicate = extra("duplicate")
    duplicate["commands"][0]["name"] = COMMAND
    manifests["duplicate"] = (with_providers(duplicate), "DUPLICATE_COMMAND",
                              "example.ball -> scene.ball.set@1 <- test.duplicate")
    first, second = extra("first"), extra("second")
    first["requires"], second["requires"] = ["test.second"], ["test.first"]
    manifests["cycle"] = (with_providers(first, second), "DEPENDENCY_CYCLE",
                          "test.first -> test.second -> test.first")
    broken = load(MANIFEST)
    broken["plugins"][0]["commands"][0]["input"]["speed"]["min"] = 1000001
    manifests["schema"] = (broken, "INVALID_MANIFEST", "command schema")
    unsupported = load(MANIFEST)
    unsupported["plugins"][0]["isolation"] = "unavailable"
    manifests["isolation"] = (unsupported, "ISOLATION_UNAVAILABLE", "example.ball")
    bad_version = load(MANIFEST)
    bad_version["plugins"][0]["contract"] = "2.x"
    manifests["incompatible"] = (bad_version, "INVALID_MANIFEST", "provider, version or declaration")
    results = {}

    def while_active(gate):
        baseline = raw_tip(p.path)
        need(gate["context"]["phase"] == "ACCEPT", "session not live")
        for key, (candidate, code, detail) in manifests.items():
            path = p.out / (key + "-manifest.json")
            json_file(path, candidate)
            p.manifest = path
            frames = p.call("plan", expected=3, label=key)
            results[key] = [error_of(frames), frames[-1]["detail"]]
            need(raw_tip(p.path) == baseline and not trace(frames, "spawn"), "preflight caused mutations")
        p.manifest = initial

    frames, _ = p.interrupt("accepted", [R1], on_gate=while_active, label="live")
    before = trace(frames, "ready")[0]["registry"]
    after = trace(frames, "discover")[0]["registry"]
    closed = trace(frames, "closed")[0]["registry"]
    report = p.out / "registry.json"
    json_file(report, dict(before=before, after=after, closed=closed, conflicts=results,
                           processes=trace(frames, "exit")))
    _, _, verified = checked(p, "t01")
    run.record("T01.valid", [[COMMAND], [COMMAND], [], ["OK"], 1], [before, after, closed, receipts(frames),
               count(frames)], report, p.out / "live.json", verified, start=p.start)
    for key, (_, code, detail) in manifests.items():
        run.record("T01." + key, [[code, detail], [COMMAND], [COMMAND]], [results[key], before, after],
                   report, p.out / (key + ".json"), p.out / (key + "-manifest.json"), start=p.start)


def t02(run):
    p = run.new("T02/schema", with_providers(extra("invalid")), True).prepare()
    invalid = {**R3, "args": {"speed": 0, "target": TARGET}}
    bad_output = invocation("invalid", version=8)
    inputs = [R1, invalid, bad_output]
    (p.out / "inputs.jsonl").write_bytes(request_bytes(inputs))
    frames = p.call("run", requests=inputs, label="calls")
    bundle, rows, verified = checked(p, "t02")
    replies = trace(frames, "receipt")
    need(replies == lines(bundle / "receipts.jsonl") and len(replies) == 3, "correlated receipts")
    cases = [("success", "OK", 1, ["ACCEPT", "INTENT", "COMMIT"]),
             ("input", "INVALID_INPUT", 0, ["ACCEPT", "DENY"]),
             ("output", "INVALID_OUTPUT", 1, ["ACCEPT", "INTENT", "FAIL"])]
    for i, (case, status, dispatches, phases) in enumerate(cases):
        reply = replies[i]
        rid = reply["request"]
        actual = [reply["status"], count(frames, rid), action_names(rows, rid), reply["version"],
                  rows[reply["audit_ref"] - 1]["state"], snapshot(frames[-1])]
        run.record("T02." + case, [status, dispatches, phases, 8, FINAL, DONE], actual, p.out / "calls.json",
                   p.out / "inputs.jsonl", bundle / "chain.jsonl", verified, start=p.start)
    other = run.new("T02/transport").prepare()
    private = "SYNTHETIC_NEVER_LOG_THIS"
    inputs = [{**R1, "actor": "deployment-owner", "token": private}, *(
        {**R1, "args": {**R1["args"], k: 1}} for k in ["hit_flag", "hit_delta", "total_hits", "v", "x", "phase"])]
    payload = b'not-json\n{"command":"x","command":"y"}\n[]\n' + request_bytes(inputs) + b"x" * 8193 + b"\n"
    bad = other.call("run", data=payload, label="bad-inputs")
    b, records, verified = checked(other, "t02-transport")
    need(not any(private.encode() in file.read_bytes() for file in b.iterdir()), "sensitive material leaked")
    run.record("T02.transport", [["INVALID_JSON", "INVALID_JSON", "NOT_A_REQUEST", "TRANSPORT_LIMIT"],
               ["INVALID_INPUT"] * 7, 0, 7, NEW],
               [[f["error"] for f in trace(bad, "transport")], receipts(bad), count(bad),
                len([r for r in records if r["phase"] == "ACCEPT"]), snapshot(bad[-1])],
               other.out / "bad-inputs.json", b / "chain.jsonl", verified, start=other.start)


def t03(run):
    missing = run.new("T03/absent").prepare(approve=False)
    frames = missing.call("run", requests=[R1], expected=3, label="unapproved")
    b, rows, v = checked(missing, "t03-missing")
    run.record("T03.no-approval", ["NO_APPROVAL", 0, 0, NEW, ["INIT", "OPEN", "BOOT_DENY", "CLOSE"]],
               [error_of(frames), count(frames), len(trace(frames, "spawn")),
                snapshot(load(b / "state.json")), [r["phase"] for r in rows]],
               missing.out / "unapproved.json", b / "chain.jsonl", v, start=missing.start)
    for name, code in (("declaration", "DECLARATION_DENIED"), ("approval", "APPROVAL_DENIED"),
                       ("policy", "SCOPE_DENIED"), ("ceiling", "SESSION_DENIED"),
                       ("target", "SCOPE_DENIED"), ("bytes", "RESOURCE_LIMIT"), ("time", "TIME_LIMIT")):
        raw = load(MANIFEST)
        if name == "declaration":
            raw["plugins"][0]["permissions"] = []
        p = run.new("T03/" + name, raw, True).prepare(grant_options=("--case", "policy") if name == "approval" else ())
        options = ("--case", name) if name in {"policy", "ceiling", "bytes", "time"} else ()
        request = {**R1, "args": R2["args"]} if name == "target" else R1
        frames = p.call("run", *options, requests=[request], label="denial")
        b, rows, verified = checked(p, "t03-" + name)
        event = next(r for r in rows if r["phase"] == "DENY")
        run.record("T03." + name, [[code], 0, NEW, ["ACCEPT", "DENY"], "test-operator", request["args"]["target"]],
                   [receipts(frames), count(frames), snapshot(frames[-1]), action_names(rows, event["request"]),
                    event["actor"], event["scope"]], p.out / "denial.json", b / "chain.jsonl", verified, start=p.start)

    for name, plugin, code, dispatches in (("child-scope", "child", "CHILD_SCOPE_DENIED", 1),
                                            ("depth", "recursive", "DEPTH_LIMIT", 4),
                                            ("calls", "recursive", "CALL_LIMIT", 1)):
        p = run.new("T03/" + name, with_providers(extra(plugin)), True).prepare()
        options = ("--case", "calls") if name == "calls" else ()
        frames = p.call("run", *options, requests=[invocation(plugin)], label="nested")
        b, rows, verified = checked(p, "t03-" + name)
        attempts = [r for r in rows if r["phase"] == "ACCEPT"]
        end = [r["status"] for r in rows if r["phase"] in {"DENY", "FAIL"}]
        for index, request in enumerate(attempts):
            need(request["root"] == attempts[0]["request"] and request["budget"]["depth"] == index and
                 request["parent"] == (attempts[index - 1]["request"] if index else None), "causal IDs")
            if index:
                prev = attempts[index - 1]["budget"]
                need(request["actor"] == "plugin-test." + plugin and
                     all(request["budget"][k] <= prev[k] for k in ("bytes", "calls", "deadline")), "delegation")
        run.record("T03." + name, [dispatches, dispatches + 1, [code] + ["CHILD_DENIED"] * dispatches, NEW],
                   [count(frames), len(attempts), end, snapshot(frames[-1])],
                   p.out / "nested.json", b / "chain.jsonl", verified, start=p.start)

    p = run.new("T03/child-commit", with_providers(extra("nested")), True).prepare()
    frames = p.call("run", requests=[invocation("nested")], label="nested")
    b, rows, verified = checked(p, "t03-child-commit")
    completed = [r for r in rows if r["phase"] in {"COMMIT", "FAIL"}]
    run.record("T03.child-commit", [["OK", "VERSION_CONFLICT"], 2, True, DONE],
               [[r["status"] for r in completed], count(frames), completed[0]["parent"] == completed[1]["request"],
                snapshot(frames[-1])], p.out / "nested.json", b / "chain.jsonl", verified, start=p.start)
    for name, req, status in [("event-budget", R3, "CALL_LIMIT"), ("event-scope", R2, "CHILD_SCOPE_DENIED")]:
        p = run.new("T03/" + name, lab=True).prepare()
        opts = ("--case", "calls") if name == "event-budget" else ()
        first = p.call("run", *opts, requests=[R1], label="parent")
        event = trace(first, "notification")[0]["event"]
        follow = p.call("run", "--follow", event["id"], requests=[req], label="forward")
        b, rows, verified = checked(p, "t03-" + name)
        denied = next(row for row in rows if row["phase"] == "DENY")
        original = next(row for row in rows if row["phase"] == "COMMIT")
        run.record("T03." + name, [[status], 0, True, True, DONE],
                   [receipts(follow), count(follow), denied["root"] == denied["parent"] == event["request"],
                    all(denied["budget"][k] <= original["budget"][k] for k in ("deadline", "bytes", "calls")),
                    snapshot(follow[-1])], p.out / "forward.json", b / "chain.jsonl", verified, start=p.start)


def t04(run):
    p = run.new("T04/closed").prepare()
    first = raw_tip(p.path)
    p.preserve("before")
    off = p.call("run", "--audit", "off", requests=[R1], expected=3, label="disabled")
    run.record("T04.disabled", ["AUDIT_REQUIRED", 0, True, "unknown"],
               [error_of(off), len(trace(off, "spawn")), first == raw_tip(p.path), off[-1]["unobserved_interval"]],
               p.out / "disabled.json", p.out / "before/audit.sqlite", start=p.start)
    fault = p.call("run", "--fault", "open", lab=True, requests=[R1], expected=4, label="unavailable")
    diagnostic = p.status()
    p.preserve("after")
    run.record("T04.unavailable", ["AUDIT_UNAVAILABLE", 0, 0, True, "unknown", NEW],
               [error_of(fault), len(trace(fault, "spawn")), count(fault), first == raw_tip(p.path),
                fault[-1]["unobserved_interval"], snapshot(diagnostic)],
               p.out / "unavailable.json", p.out / "after/audit.sqlite", p.last, start=p.start)
    p = run.new("T04/outcomes", with_providers(extra("fail")), True).prepare()
    requests = [R1, R2, invocation("fail", version=8)]
    frames = p.call("run", requests=requests, label="calls")
    b, rows, verified = checked(p, "t04")
    replies = trace(frames, "receipt")
    need(replies == lines(b / "receipts.jsonl") and len(replies) == 3, "missing process or terminal receipt")
    for case, status, phases, calls, reply in zip(
            ["success", "denial", "handler-failure"], ["OK", "SCOPE_DENIED", "HANDLER_FAILED"],
            [["ACCEPT", "INTENT", "COMMIT"], ["ACCEPT", "DENY"], ["ACCEPT", "INTENT", "FAIL"]],
            [1, 0, 1], replies):
        rid = reply["request"]
        positions = [r["seq"] for r in rows if r["request"] == rid]
        need(positions[-1] == reply["audit_ref"] and positions == sorted(set(positions)), "phase positions")
        run.record("T04." + case, [status, phases, calls, DONE],
                   [reply["status"], action_names(rows, rid), count(frames, rid), snapshot(frames[-1])],
                   p.out / "calls.json", b / "chain.jsonl", b / "receipts.jsonl", verified, start=p.start)


    from faults import sql_fault
    storage = run.new("T04/sqlite").prepare()
    anchor = run.checkpoint(storage, "t04-before-open")
    storage.preserve("before")
    sql_fault(storage, "OPEN")
    failed = storage.call("run", requests=[R1], expected=4, label="open-failed")
    storage.preserve("interrupted")
    diagnosis = storage.call("recover", "--checkpoint", anchor, label="after")[-1]
    need(failed[-1]["detail"].startswith("sqlite") and diagnosis["resolved"] == [], "failed OPEN")
    run.record("T04.sqlite-open", ["AUDIT_UNAVAILABLE", 0, 0, NEW, True],
               [error_of(failed), len(trace(failed, "spawn")), count(failed), snapshot(diagnosis["snapshot"]),
                load(anchor) == diagnosis["before"] == diagnosis["after"]],
               storage.out / "open-failed.json", storage.out / "interrupted/audit.sqlite",
               storage.out / "after.json", start=storage.start)


def t05(run):
    from faults import chain_faults, interrupted, lost_confirmation, write_failures, writer_and_tree
    write_failures(run)
    interrupted(run)
    lost_confirmation(run)
    chain_faults(run)
    writer_and_tree(run)


def t06(run):
    for title, name, size, digest in (
        ("d1", "audit_0001.bin", 279, "8a88d92332a97f89566a8bab23cb6668743fdb9a0eff8975617d9878bd7632ce"),
        ("exp1", "g1_0001.bin", 802, "aa47e4fa38154eb8387e504d37b82487b146d20fda9546515b6ce2842e306d77")
    ):
        report, dest = run.verify(FIX / name, title + "-vector", vector=True)
        run.record("T06." + title, [size, digest, True],
                   [report["bytes"], report["file_sha256"], report["input_files_unchanged"]], dest)
    p = run.new("verify/original").prepare()
    p.call("run", requests=[R1, R2], label="execution")
    anchor = run.checkpoint(p, "t06-trusted")
    anchor_digest = fingerprint(anchor)
    source, rows, proof = checked(p, "t06-original")
    before = snapshot_files(source)
    envelopes = lines(source / "chain.jsonl")
    last = len(rows)
    intent = next(row["seq"] for row in rows if row["phase"] == "INTENT")
    commit = next(row["seq"] for row in rows if row["phase"] == "COMMIT")
    original, isolated = run.verify(source, "t06-isolated", anchor, isolated=True)
    run.record("T06.independent", [[1, last], [], [], True, DONE],
               [original["checkpoint_coverage"], original["unresolved"], original["missing_attachments"],
                original["input_files_unchanged"], snapshot(original["computed"])],
               source / "chain.jsonl", isolated, proof, isolated.with_name("t06-isolated-custody.json"), start=p.start)

    def variant(name):
        path = run.out / "verify" / "mutations" / name
        shutil.copytree(source, path)
        return path

    def rewrite(folder, data, rechain=False):
        if rechain:
            prev = "0" * 64
            for record in data:
                record["body"]["prev"] = prev
                record["hash"] = prev = checksum(canonical(record["body"]))
        (folder / "chain.jsonl").write_bytes(request_bytes(data))

    def reject(name, path, reason, position, cp=None, expected=1):
        report, report_path = run.verify(path, name, cp, expected=expected)
        err = report["first_error"]
        run.record("T06." + name, [reason, position, expected],
                   [err["code"], err["position"], run.commands[-1]["exit"]], report_path,
                   path / "chain.jsonl", source / "chain.jsonl")
        return report

    data = deepcopy(envelopes)
    data[intent - 1]["body"]["status"] = "MODIFIED"
    changed = variant("changed")
    rewrite(changed, data)
    reject("changed", changed, "BODY_HASH", intent, anchor)
    gap = variant("gap")
    rewrite(gap, envelopes[:intent - 1] + envelopes[intent:])
    reject("gap", gap, "SEQUENCE", intent, anchor)
    order = variant("order")
    data = deepcopy(envelopes)
    data[intent - 1], data[intent] = data[intent], data[intent - 1]
    rewrite(order, data)
    reject("order", order, "SEQUENCE", intent)
    semantic = variant("semantic")
    data = deepcopy(envelopes)
    data[intent - 1]["body"].update(phase="COMMIT", status="OK")
    rewrite(semantic, data, rechain=True)
    need(all(checksum(canonical(row["body"])) == row["hash"] for row in data), "self-consistency setup")
    reject("semantic", semantic, "PHASE_ORDER", intent)
    business = variant("business")
    data = deepcopy(envelopes)
    bad = data[commit - 1]["body"]
    bad["output"] = {"speed": 3}
    bad["output_hash"] = checksum(canonical(bad["output"]))
    for row in data[commit - 1:]:
        row["body"]["state"]["speed"] = 3
        row["body"]["state_hash"] = checksum(canonical(row["body"]["state"]))
    rewrite(business, data, rechain=True)
    reject("business", business, "RESULT_MISMATCH", commit)
    unknown = variant("unknown")
    data = deepcopy(envelopes)
    data[0]["body"]["format"] = "BEA-unpublished"
    rewrite(unknown, data, rechain=True)
    reject("unknown", unknown, "UNSUPPORTED_FORMAT", 1)
    torn = variant("torn")
    path = torn / "chain.jsonl"
    path.write_bytes(path.read_bytes()[:-17])
    reject("torn", torn, "INCOMPLETE_TAIL", last)
    truncated = variant("truncated")
    rewrite(truncated, envelopes[:-1])
    state = load(truncated / "state.json")
    state["tip"].update(seq=last - 1, hash=envelopes[-2]["hash"])
    (truncated / "state.json").write_bytes(canonical(state))
    reject("truncated", truncated, "TRUNCATED", last, anchor)
    prefix, untrusted = run.verify(truncated, "prefix-no-checkpoint")
    run.record("T06.unanchored-prefix", ["consistent", "unknown", "unknown", last - 1],
               [prefix["internal"], prefix["tail_coverage"], prefix["checkpoint_coverage"], prefix["records_checked"]],
               untrusted, truncated / "chain.jsonl")
    partial = run.anchors / "t06-prefix.json"
    json_file(partial, {**load(anchor), "seq": intent, "hash": envelopes[intent - 1]["hash"]})
    report, out = run.verify(source, "prefix-checkpoint", partial)
    run.record("T06.prefix-coverage", [[1, intent], "unknown"],
               [report["checkpoint_coverage"], report["tail_coverage"]], out)
    for name, file, reason in (("state", "state.json", "STATE_EXPORT"),
                                ("receipt", "receipts.jsonl", "RECEIPT_EXPORT"),
                                ("event", "events.jsonl", "EVENT_EXPORT")):
        directory = variant(name)
        dest = directory / file
        if name == "state":
            snap = load(dest)
            snap["state"]["v"] = 2
            dest.write_bytes(canonical(snap))
        else:
            data = lines(dest)
            data[0]["request"] = "q999"
            dest.write_bytes(request_bytes(data))
        reject(name, directory, reason, file)
    missing = variant("missing")
    (missing / "initial.json").unlink()
    report = reject("missing", missing, "MISSING_ATTACHMENT", "bundle", expected=2)
    need(report["missing_attachments"] == ["initial.json"] and report["business_replay"] == "unknown",
         "false replay on missing input")
    link = variant("previous")
    data = deepcopy(envelopes)
    data[2]["body"]["prev"] = "0" * 64
    data[2]["hash"] = checksum(canonical(data[2]["body"]))
    rewrite(link, data)
    reject("previous", link, "PREVIOUS_HASH", 3)
    for label, pos, reason in (
            ("budget", intent, "BUDGET_RESET"), ("false-denial", commit + 2, "FALSE_INPUT_DENIAL"),
            ("forged-status", commit + 2, "DENY_REASON"), ("grant", 2, "GRANT_BINDING"),
            ("type", intent - 1, "REQUEST_TYPE")):
        path = variant(label)
        data = deepcopy(envelopes)
        body = data[pos - 1]["body"]
        if label == "budget":
            body["budget"]["calls"] += 1
        elif label == "grant":
            body["detail"]["grant"]["subject"] = "other-operator"
        elif label == "type":
            body["input"] = [body["input"]]
            body["input_hash"] = checksum(canonical(body["input"]))
        else:
            body["status"] = "INVALID_INPUT" if label == "false-denial" else "OK"
            receipts_copy = lines(path / "receipts.jsonl")
            receipts_copy[-1]["status"] = body["status"]
            (path / "receipts.jsonl").write_bytes(request_bytes(receipts_copy))
        rewrite(path, data, rechain=True)
        state = load(path / "state.json")
        state["tip"]["hash"] = data[-1]["hash"]
        (path / "state.json").write_bytes(canonical(state))
        reject(label, path, reason, pos)
    inside = variant("checkpoint-inside")
    shutil.copyfile(anchor, inside / "claimed.json")
    reject("checkpoint-inside", inside, "CHECKPOINT_INSIDE_BUNDLE", "bundle", inside / "claimed.json")
    wrong = run.anchors / "t06-wrong.json"
    json_file(wrong, {**load(anchor), "hash": "f" * 64})
    reject("wrong-checkpoint", variant("wrong-checkpoint"), "CHECKPOINT_CONFLICT", last, wrong)
    altered = variant("metadata")
    meta = load(altered / "manifest.json")
    meta["plugins"][0]["commands"][0]["effect"] = "unrecognized"
    (altered / "manifest.json").write_bytes(canonical(meta))
    reject("metadata", altered, "MANIFEST_SCHEMA", "manifest.json")
    duplicate = variant("duplicate-key")
    raw = (duplicate / "chain.jsonl").read_bytes()
    (duplicate / "chain.jsonl").write_bytes(raw.replace(b'{"body":', b'{"body":null,"body":', 1))
    reject("duplicate-key", duplicate, "NONCANONICAL", 1)
    need(snapshot_files(source) == before and fingerprint(anchor) == anchor_digest, "baseline or reference mutated")


def t07(run):
    for actor in ("example.ball", "ai"):
        p = run.new("T07/self-" + actor).prepare(approve=False)
        denied = p.call("approve-test", "--as", actor, "--plan", p.plan["plan"], expected=3, label="self-approval")
        refused = p.call("run", requests=[R1], expected=3, label="still-disabled")
        b, rows, report = checked(p, "t07-self-" + actor)
        run.record("T07.self-" + actor, ["ROOT_REQUIRED", "NO_APPROVAL", 0, 0, NEW],
                   [error_of(denied), error_of(refused), len(trace(refused, "spawn")),
                    len([r for r in rows if r["phase"] == "GRANT"]), snapshot(load(b / "state.json"))],
                   p.out / "self-approval.json", p.out / "still-disabled.json", b / "chain.jsonl", report, start=p.start)
    p = run.new("T07/self-wire", with_providers(extra("self-approve")), True).prepare()
    forged = p.call("run", requests=[invocation("self-approve")], label="forged-output")
    b, rows, report = checked(p, "t07-self-wire")
    run.record("T07.plugin-wire", [["INVALID_OUTPUT"], 1, NEW, 1],
               [receipts(forged), count(forged), snapshot(forged[-1]), len([r for r in rows if r["phase"] == "GRANT"])],
               p.out / "forged-output.json", b / "chain.jsonl", report, start=p.start)
    p = run.new("T07/target").prepare()
    changed = p.call("run", requests=[{**R1, "args": R2["args"]}], label="target-changed")
    b, rows, report = checked(p, "t07-target")
    run.record("T07.target", [["SCOPE_DENIED"], 0, NEW],
               [receipts(changed), count(changed), snapshot(changed[-1])],
               p.out / "target-changed.json", b / "chain.jsonl", report, start=p.start)
    for name, reason in (("plan", "PLAN_CHANGED"), ("image", "ARTIFACT_CHANGED")):
        p = run.new("T07/" + name, lab=name == "plan").prepare()
        if name == "plan":
            altered = load(MANIFEST)
            altered["plugins"][0]["optional"] = ["file.write:exports/draft"]
            p.manifest = p.out / "changed.json"
            json_file(p.manifest, altered)
        else:
            p.plugin = run.bin / "fault-provider.exe"
        preview = p.call("plan", label="preflight")[-1]
        frames = p.call("run", requests=[R1], expected=3, label="stale-approval")
        b, _, report = checked(p, "t07-" + name)
        run.record("T07." + name, [reason, True, reason, 0, NEW],
                   [preview["difference"], p.plan["plan"] != preview["plan"], error_of(frames),
                    len(trace(frames, "spawn")), snapshot(load(b / "state.json"))],
                   p.out / "preflight.json", p.out / "stale-approval.json", b / "chain.jsonl", report, start=p.start)

    for name, point, status, dispatches in (
        ("before-dispatch", "intent", "AUTH_CHANGED", 0),
        ("in-flight", "staged", "AUTH_CHANGED", 1),
        ("in-flight-plan", "staged", "PLAN_CHANGED", 1),
        ("in-flight-image", "staged", "ARTIFACT_CHANGED", 1),
    ):
        p = run.new("T07/" + name)
        if name == "in-flight-plan":
            p.manifest = p.out / "live-manifest.json"
            shutil.copyfile(MANIFEST, p.manifest)
        if name == "in-flight-image":
            p.plugin = run.scratch / (name + ".exe")
            shutil.copyfile(run.bin / "ball.exe", p.plugin)
        p.prepare()
        p.preserve("before")
        decisions = []

        def change(gate):
            need(raw_tip(p.path)["seq"] == gate["context"].get("intent", gate["context"].get("seq")),
                 "change outside barrier")
            if name == "in-flight-plan":
                source = load(p.manifest)
                source["plugins"][0]["optional"] = ["file.write:exports/draft"]
                p.manifest.write_bytes(canonical(source))
            elif name == "in-flight-image":
                old = fingerprint(p.plugin)
                shutil.copyfile(run.bin / "fault-provider.exe", p.plugin)
                json_file(p.out / "changed-image.json", dict(previous=old, actual=fingerprint(p.plugin)))
            else:
                decisions.append(p.call("revoke-test", "--as", "deployment-owner", label="revocation")[-1])
        frames, observation = p.interrupt(point, [R1], on_gate=change)
        p.preserve("after")
        if decisions:
            need(decisions[0]["authority"]["epoch"] == 2 and decisions[0]["authority"]["enabled"] is False,
                 "live authority did not advance")
            later = p.call("run", requests=[R1], expected=3, label="later-rejected")
            run.record("T07." + name + "-next", ["REVOKED", 0, 0],
                       [error_of(later), len(trace(later, "spawn")), count(later)],
                       p.out / "revocation.json", p.out / "later-rejected.json", start=p.start)
        b, rows, report = checked(p, "t07-" + name)
        intent_row = next(r for r in rows if r["phase"] == "INTENT")
        terminal = next(r for r in rows if r["phase"] == "FAIL")
        if decisions:
            rev = next(r for r in rows if r["phase"] == "REVOKE")
            need(intent_row["seq"] < rev["seq"] < terminal["seq"] and
                 intent_row["epoch"] < rev["epoch"] == terminal["epoch"], "revocation fence")
        need(intent_row["seq"] == observation["confirmed_tip"]["seq"], "wrong point")
        run.record("T07." + name, [[status], dispatches, NEW, 0],
                   [receipts(frames), count(frames), snapshot(frames[-1]), len(trace(frames, "notification"))],
                   p.out / "interruption.json", p.out / "interruption-observer.json", b / "chain.jsonl",
                   report, start=p.start)

    import time
    p = run.new("T07/expired").prepare(approve=False)
    grant = p.approve("--ttl-ms", "1")
    delay = grant["expires"] / 1000 - time.time()
    if delay > 0:
        time.sleep(delay)
    stale = p.call("run", requests=[R1], expected=3, label="expired")
    b, _, report = checked(p, "t07-expired")
    run.record("T07.expiry", ["EXPIRED", 0, NEW],
               [error_of(stale), len(trace(stale, "spawn")), snapshot(load(b / "state.json"))],
               p.out / "expired.json", b / "chain.jsonl", report, start=p.start)
    lookup_rights(run)


def lookup_rights(run):
    p = run.new("T07/read-back").prepare()
    approved = p.call("plan", label="authorized")[-1]
    result = trace(p.call("run", requests=[R1], label="run"), "receipt")[0]
    rid = result["request"]
    active = p.call("status", "--request", rid, label="active")[-1]
    positions = [raw_tip(p.path)]
    errors = []
    paths = []
    for scenario in ["no-read", "policy", "ceiling"]:
        attempt = p.call("status", "--request", rid, "--case", scenario, lab=True,
                         expected=3, label="read-" + scenario)
        paths.append(p.last)
        need(not trace(attempt, "receipt"), "protected read returned sensitive result")
        errors.append(error_of(attempt))
        positions.append(raw_tip(p.path))
    run.record("T07.read-live", [result, ["READ_DENIED"] * 3, True],
               [active, errors, all(tip == positions[0] for tip in positions)],
               p.out / "run.json", p.out / "active.json", *paths, start=p.start)
    p.call("revoke-test", "--as", "deployment-owner", label="revoke")
    revoked = p.call("plan", label="revoked-plan")[-1]
    denied = p.call("status", "--request", rid, expected=3, label="after-revoke")
    b, _, report = checked(p, "t07-read-revoked")
    run.record("T07.read-revoked", ["READ_DENIED", 0, DONE],
               [error_of(denied), len(trace(denied, "receipt")), snapshot(load(b / "state.json"))],
               p.out / "revoke.json", p.out / "after-revoke.json", b / "chain.jsonl", report, start=p.start)
    stages = [p.plan, approved, revoked]
    run.record("T07.plan-lifecycle", [[False, True, False], ["NO_APPROVAL", None, "REVOKED"], 1],
               [[s["enabled"] for s in stages], [s["approval_error"] for s in stages],
                len({s["plan"] for s in stages})], p.out / "02-plan.json", p.out / "authorized.json",
               p.out / "revoked-plan.json", start=p.start)


def t08(run):
    for label, name, required, reason, code in (
        ("optional", "exit", False, "PLUGIN_EXIT", 73),
        ("required", "exit", True, "PLUGIN_EXIT", 73),
        ("timeout", "hang", True, "PLUGIN_TIMEOUT", 125),
        ("oversize", "flood", False, "FRAME_LIMIT", 125),
        ("wire", "bad-wire", True, "HANDSHAKE_FAILED", 125),
    ):
        provider = extra(name, required=required)
        p = run.new("T08/" + label, with_providers(provider), True).prepare()
        frames = p.call("run", requests=[R1], expected=3 if required else 0, label="process")
        b, rows, proof = checked(p, "t08-" + label)
        starts, exits = trace(frames, "spawn"), trace(frames, "exit")
        need(len(starts) == 2 and sorted(f["pid"] for f in starts) == sorted(f["pid"] for f in exits)
             and all(f["reaped"] for f in exits), "orphaned or unobserved child")
        failing = next(f for f in exits if f["instance"] == provider["id"])
        load_phase = "LOAD_FAIL" if required else "DEGRADE"
        failure = next(r for r in rows if r["phase"] == load_phase)
        need(failure["provider"] == provider["id"] and failure["status"] == reason and
             not any(r["phase"] == "ACTIVATE" and r["provider"] == provider["id"] for r in rows),
             "failed provider registered")
        if required:
            need(error_of(frames) == reason and not trace(frames, "ready") and provider["id"] in frames[-1]["detail"]
                 and not [r for r in rows if r["phase"] == "READY"], "business incorrectly started")
            registry = next(r for r in rows if r["phase"] == "ROLLBACK")["detail"]["registry"]
        else:
            ready = trace(frames, "ready")[0]
            need(ready["degraded"] == [{"id": provider["id"], "error": reason}]
                 and receipts(frames) == ["OK"], "optional failure did not degrade")
            registry = ready["registry"]
        result = dict(before=[], published=registry, failed_provider=provider["id"],
                      attempted=[r["provider"] for r in rows if r["phase"] == "LOAD_INTENT"],
                      conclusion=load_phase, exits=exits)
        json_file(p.out / "registry.json", result)
        run.record("T08." + label, [reason, code, [] if required else [COMMAND], int(not required), NEW if required else DONE],
                   [failing["reason"], failing["exit_code"], registry, count(frames), snapshot(load(b / "state.json"))],
                   p.out / "registry.json", p.out / "process.json", p.out / "manifest.json",
                   b / "chain.jsonl", proof, start=p.start)

    for name, required, status, exit_code in (("crash", False, "PLUGIN_EXIT", 74),
                                               ("timeout", True, "PLUGIN_TIMEOUT", 125)):
        p = run.new("T08/active-" + name, with_providers(extra(name, required)), True).prepare()
        frames = p.call("run", requests=[invocation(name), R1], label="running")
        b, rows, report = checked(p, "t08-active-" + name)
        fault = next(f for f in trace(frames, "exit") if f["instance"] == "test." + name)
        need(fault["reaped"] and fault["exit_code"] == exit_code and fault["reason"] == status, "missing process failure")
        need(any(r["phase"] == "STOP" and r["provider"] == "test." + name and r["status"] == status
                 for r in rows), "missing deregistration")
        run.record("T08.active-" + name,
                   [[status] if required else [status, "OK"], [] if required else [COMMAND], int(required),
                    NEW if required else DONE],
                   [receipts(frames), trace(frames, "discover")[0]["registry"], len(trace(frames, "blocked")),
                    snapshot(frames[-1])], p.out / "running.json", b / "chain.jsonl", report, start=p.start)


def t09(run):
    p = run.new("T09/restart").prepare()
    first = p.call("run", requests=[R1], label="first")
    original = trace(first, "receipt")[0]
    need(original["phase"] == "COMMIT" and original["result"] == {"speed": 2}, "first receipt")
    p.preserve("after-first")
    conflict = {**R1, "args": {**R1["args"], "speed": 3}}
    stale = {**R1, "key": "different-key"}
    requests = [R1, conflict, stale, {**R1, "args": R2["args"]}]
    (p.out / "retries.jsonl").write_bytes(request_bytes(requests))
    repeat = p.call("run", requests=requests, label="restart")
    rejected = p.call("run", "--case", "no-read", lab=True, requests=[R1], label="read-restricted")
    b, rows, report = checked(p, "t09-retry")
    replies = trace(repeat, "receipt")
    need(len(replies) == 4 and count(repeat) == count(rejected) == 0 and
         len({f["request"] for f in replies + [original]}) == 5 and len(lines(b / "events.jsonl")) == 1,
         "retry not independently accepted")
    need(replies[0]["commit_ref"] == original["commit_ref"] and replies[0]["result"] == original["result"] and
         replies[0]["original_request"] == original["request"] and replies[0]["audit_ref"] > original["audit_ref"],
         "first reference lost")
    need(len([r for r in rows if r["phase"] == "INTENT"]) == len([r for r in rows if r["phase"] == "COMMIT"]) == 1,
         "retry duplicated effect")
    for label, expected, answer in zip(("same", "different", "stale", "recheck-scope", "recheck-read"),
                                      ("REPLAYED", "KEY_CONFLICT", "VERSION_CONFLICT", "SCOPE_DENIED", "READ_DENIED"),
                                      replies + trace(rejected, "receipt")):
        run.record("T09." + label, [expected, 0, ["ACCEPT", "REPLAY" if expected == "REPLAYED" else "DENY"], DONE],
                   [answer["status"], count(repeat, answer["request"]), action_names(rows, answer["request"]),
                    snapshot(rejected[-1])], p.out / "first.json", p.out / "restart.json",
                   p.out / "read-restricted.json", b / "chain.jsonl", report, start=p.start)
    advanced = p.call("run", requests=[R3, R1], label="after-advance")
    later = trace(advanced, "receipt")[-1]
    b, rows, rechecked = checked(p, "t09-advanced", "advanced")
    run.record("T09.advanced", [["OK", "REPLAYED"], 1, 9, 8, original["commit_ref"], {"speed": 2}, 3],
               [receipts(advanced), count(advanced), later["version"], later["result_version"],
                later["commit_ref"], later["result"], advanced[-1]["state"]["speed"]],
               p.out / "after-advance.json", b / "receipts.jsonl", rechecked, start=p.start)

    from faults import recap
    cut = run.new("T09/lost").prepare()
    cut.preserve("before")
    lost, proof = cut.interrupt("committed", [R1])
    need(count(lost) == 1 and not trace(lost, "receipt") and not trace(lost, "notification"), "reply escaped barrier")
    commit = proof["barrier"]["context"]
    cut.preserve("interrupted")
    anchor = run.checkpoint(cut, "t09-interrupted")
    pre, one, two = recap(cut, anchor, [])
    found = cut.call("status", "--request", commit["request"], label="lookup")[-1]
    retry = cut.call("run", "--delivery", "redeliver", requests=[R1], label="retry")
    replay = trace(retry, "receipt")[0]
    again = cut.call("run", "--delivery", "redeliver", label="redelivered")
    b, rows, report = checked(cut, "t09-lost")
    need(commit["seq"] == found["commit_ref"] == replay["commit_ref"] == load(anchor)["seq"] and
         replay["original_request"] == found["request"] and found["result"] == replay["result"],
         "lost receipt query")
    run.record("T09.disconnect", [[8, FINAL, 1, 0, 0, 0], ["REPLAYED"], 0, DONE],
               [snapshot(pre), receipts(retry), count(retry), snapshot(retry[-1])],
               cut.out / "interruption-observer.json", cut.out / "lookup.json", cut.out / "retry.json",
               cut.out / "recover-once.json", cut.out / "recover-twice.json", report, start=cut.start)
    notices = trace(retry, "notification") + trace(again, "notification")
    dedup = dict(ids=[n["event"]["id"] for n in notices], duplicates=[n["duplicate"] for n in notices],
                 source=commit["request"], commit_ref=commit["seq"], business_events=len(lines(b / "events.jsonl")),
                 delivered=again[-1]["delivered"])
    json_file(cut.out / "dedup.json", dedup)
    run.record("T09.redelivery", [[commit["event"]["id"]] * 3, [False, True, True], 1, 1, DONE],
               [dedup["ids"], dedup["duplicates"], dedup["business_events"], dedup["delivered"],
                snapshot(again[-1])], cut.out / "dedup.json", cut.out / "redelivered.json",
               b / "events.jsonl", report, start=cut.start)

    p = run.new("T09/delivery-revoked").prepare()
    frames, _ = p.interrupt("committed", [R1], on_gate=lambda g:
                            p.call("revoke-test", "--as", "deployment-owner", label="revocation"))
    b, rows, report = checked(p, "t09-subscription-revoked")
    committed = next(r for r in rows if r["phase"] == "COMMIT")
    revoked = next(r for r in rows if r["phase"] == "REVOKE")
    denied = next(r for r in rows if r["phase"] == "DELIVERY_DENY")
    need(committed["seq"] < revoked["seq"] < denied["seq"] and
         denied["detail"]["event_id"] == committed["event"]["id"], "late revocation ordering")
    run.record("T09.delivery-recheck", [["OK"], 0, [8, FINAL, 1, 0, 0, 0]],
               [receipts(frames), len(trace(frames, "notification")), snapshot(frames[-1])],
               p.out / "revocation.json", p.out / "interruption.json", b / "chain.jsonl", report, start=p.start)
    p.approve()
    drained = p.call("run", label="drained")
    b, _, report = checked(p, "t09-drain", "after-reapproval")
    run.record("T09.outbox", [[committed["event"]["id"]], 0, DONE],
               [[v["event"]["id"] for v in trace(drained, "notification")], count(drained), snapshot(drained[-1])],
               p.out / "drained.json", b / "events.jsonl", report, start=p.start)


def t10(run):
    p = run.new("architecture/dual").prepare()
    seed = p.export("seed")
    before = raw_tip(p.path)
    initial = lines(seed / "chain.jsonl")
    inputs = [R1, R2]
    (p.out / "inputs.jsonl").write_bytes(request_bytes(inputs))
    memory = p.call("run", "--storage", "memory", lab=True, requests=inputs, label="memory-host")
    memory_rows = [f["record"] for f in trace(memory, "memory_record")]
    need(before == raw_tip(p.path) and memory_rows and memory_rows[0]["body"]["host"] == "memory-cli",
         "substitute failed to isolate its own journal")
    memory_bundle = p.out / "memory-bundle"
    memory_bundle.mkdir()
    for name in ("initial.json", "manifest.json", "lock.json"):
        shutil.copyfile(seed / name, memory_bundle / name)
    (memory_bundle / "chain.jsonl").write_bytes(request_bytes(initial + memory_rows))
    (memory_bundle / "receipts.jsonl").write_bytes(request_bytes(trace(memory, "receipt")))
    (memory_bundle / "events.jsonl").write_bytes(request_bytes(
        row["body"]["event"] for row in memory_rows if row["body"]["phase"] == "COMMIT"))
    (memory_bundle / "state.json").write_bytes(canonical(memory[-1]))
    memcheck, memfile = run.verify(memory_bundle, "t10-memory")
    real = p.call("run", requests=inputs, label="real-host")
    bundle, rows, report = checked(p, "t10-real", "real-bundle")
    real_run = rows[len(initial):]
    need(real_run[0]["host"] == "windows-cli" and raw_tip(p.path) != before, "real host did not persist")
    bodies = [r["body"] for r in memory_rows]

    def normalize(body):
        item = deepcopy(body)
        for name in ("host", "at", "prev"):
            item.pop(name)
        if item["budget"]:
            item["budget"].pop("deadline")
        return item

    def facts(frames, actual):
        return dict(statuses=receipts(frames), dispatches=[count(frames, r["request"])
                    for r in trace(frames, "receipt")], state=snapshot(frames[-1]),
                    phases=[r["phase"] for r in actual], ids=[v["event"]["id"] for v in trace(frames, "notification")])

    comparison = dict(substitute=facts(memory, bodies), sqlite=facts(real, real_run),
                      permitted_differences=["body.host", "body.at", "body.prev", "body.budget.deadline",
                                             "envelope.hash", "tip.hash", "process ID"],
                      storage=["volatile journal cloned at approval", "SQLite DELETE/EXTRA"],
                      same_plugin=fingerprint(p.plugin), input_digest=fingerprint(p.out / "inputs.jsonl"))
    path = run.out / "architecture" / "dual-host.json"
    json_file(path, comparison)
    need([normalize(b) for b in bodies] == [normalize(b) for b in real_run],
         "audit mismatch outside permitted volatile fields")
    need(trace(real, "receipt") == trace(memory, "receipt") and memcheck["computed"] == memory[-1],
         "semantic receipt mismatch")
    run.record("T10.real", [["OK", "SCOPE_DENIED"], [1, 0], DONE],
               [comparison["sqlite"][k] for k in ("statuses", "dispatches", "state")],
               p.out / "real-host.json", bundle / "chain.jsonl", report, start=p.start)
    run.record("T10.replacement", comparison["sqlite"], comparison["substitute"],
               p.out / "memory-host.json", memory_bundle / "chain.jsonl", memfile, path, start=p.start)
    run.record("T10.order", [b["phase"] for b in real_run], [b["phase"] for b in bodies],
               path, p.out / "inputs.jsonl", report, memfile, start=p.start)
