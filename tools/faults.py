"""Test-only storage faults. All direct SQL mutations target isolated scratch copies."""
from contextlib import closing
import sqlite3
from harness import (FINAL, INITIAL, R1, canonical, checksum, fingerprint, json_file, load, need,
                     raw_tip, snapshot_files, trace)
from scenarios import snapshot
from g1 import NEW, DONE, checked, count, error_of, extra, invocation, receipts, with_providers


def sql_fault(project, at):
    """Abort SQLite after INSERT, before the tip update and transaction commit."""
    need(at in {"ACCEPT", "INTENT", "COMMIT", "OPEN"}, "bad test injection")
    with closing(sqlite3.connect(project.path / "audit.sqlite")) as db, db:
        db.execute("""CREATE TRIGGER inject_abort AFTER INSERT ON journal
            WHEN instr(CAST(NEW.raw AS TEXT), '"phase":"%s"') > 0
            BEGIN SELECT RAISE(ABORT, 'injected row failure'); END""" % at)


def recap(p, anchor, expected):
    before = p.status()
    one = p.call("recover", "--checkpoint", anchor, label="recover-once")[-1]
    two = p.call("recover", "--checkpoint", anchor, label="recover-twice")[-1]
    need(one["before"] == before["tip"] and [r["status"] for r in one["resolved"]] == expected,
         "wrong recovery class")
    need(one["after"] == two["before"] == two["after"] == raw_tip(p.path) and not two["resolved"] and
         one["snapshot"] == two["snapshot"] and one["redispatched"] == two["redispatched"] == 0,
         "recovery is not idempotent")
    p.preserve("after-recovery")
    return before, one, two


def write_failures(run):
    for phase, n, pending, resolutions in (
        ("ACCEPT", 0, 0, []), ("INTENT", 0, 1, ["ABORT_BEFORE_INTENT"]), ("COMMIT", 1, 1, ["ABORT_LOCAL"])
    ):
        title = phase.lower()
        p = run.new("T05/" + title).prepare()
        predecessor = run.checkpoint(p, "t05-" + title + "-baseline")
        p.preserve("baseline")
        sql_fault(p, phase)
        p.preserve("armed")
        # Two messages prove the write error closes the frontend immediately.
        frames = p.call("run", requests=[R1, {**R1, "key": "blocked-second"}], expected=4, label="write-failure")
        need(error_of(frames) == "AUDIT_UNAVAILABLE" and frames[-1]["unobserved_interval"] == "unknown"
             and frames[-1]["detail"].startswith("sqlite") and not trace(frames, "receipt")
             and not trace(frames, "notification"), "false success or unclassified write error")
        p.preserve("interrupted")
        anchor = run.checkpoint(p, "t05-" + title + "-interrupted")
        pre, one, two = recap(p, anchor, resolutions)
        bundle, rows, verified = checked(p, "t05-" + title)
        need(load(predecessor)["seq"] < load(anchor)["seq"], "missing startup records")
        accepted = [r for r in rows if r["phase"] == "ACCEPT"]
        intents = [r for r in rows if r["phase"] == "INTENT"]
        need(len(accepted) == pending and all(r["input"] == R1 for r in accepted) and len(intents) == n,
             "writer admitted another request or dispatched without intent")
        if resolutions:
            need(one["resolved"][0]["request"] == accepted[0]["request"], "recovery request ID")
        detail = p.out / "positions.json"
        json_file(detail, dict(injection="SQLite AFTER INSERT trigger with RAISE(ABORT)", phase=phase,
                               durable=[(r["seq"], r["phase"]) for r in rows], admission_closed=True,
                               last_confirmed=load(anchor), dispatches=trace(frames, "dispatch")))
        run.record("T05." + title, ["AUDIT_UNAVAILABLE", n, pending, resolutions, NEW],
                   [error_of(frames), count(frames), len(pre["pending"]),
                    [r["status"] for r in one["resolved"]], snapshot(two["snapshot"])],
                   p.out / "write-failure.json", p.out / "recover-once.json", p.out / "recover-twice.json",
                   detail, bundle / "chain.jsonl", verified, start=p.start)


def interrupted(run):
    for label, point, expected_calls, resolution in (
        ("accepted", "accepted", 0, "ABORT_BEFORE_INTENT"),
        ("intent-only", "intent", 0, "ABORT_LOCAL"),
        ("local-copy", "staged", 1, "ABORT_LOCAL"),
        ("external", "staged", 1, "PENDING_REVIEW")
    ):
        external = label == "external"
        manifest = with_providers(extra("external", simulated=True)) if external else None
        p = run.new("T05/" + label, manifest, lab=external).prepare()
        req = invocation("external") if external else R1
        p.preserve("baseline")
        observed, proof = p.interrupt(point, [req])
        p.preserve("interrupted")
        anchor = run.checkpoint(p, "t05-" + label + "-interrupted")
        pre, one, two = recap(p, anchor, [resolution])
        before = [7, INITIAL, 0, 0, 1, 0]
        need(snapshot(pre) == before and proof["confirmed_tip"] == load(anchor), "uncommitted state")
        rid = proof["barrier"]["context"]["request"]
        need(one["resolved"][0]["request"] == rid, "terminal changed request identity")
        if external:
            simulated = trace(observed, "simulated-target")
            need(simulated == [dict(kind="simulated-target", request=rid, effect="sim-" + rid, stored=1,
                                    acknowledgement="withheld")], "simulated external observer")
            retry = p.call("run", requests=[req], label="unsafe-retry")
            need(receipts(retry) == ["PENDING_REVIEW"] and count(retry) == 0 and
                 not trace(retry, "simulated-target"), "blind retry")
            run.record("T05.external-retry", [0, "PENDING_REVIEW", [rid]],
                       [count(retry), receipts(retry)[0], retry[-1]["review"]],
                       p.out / "unsafe-retry.json", p.out / "interruption.json", start=p.start)
        b, rows, report = checked(p, "t05-" + label)
        expect = [7, INITIAL, 0, 0, 0, int(external)]
        need(load(report)["unresolved"] == ([rid] if external else []), "unknown effect missing")
        need(not [r for r in rows if r["phase"] == "COMMIT"], "spurious business recovery")
        run.record("T05." + label, [expected_calls, resolution, expect, True],
                   [count(observed), one["resolved"][0]["status"], snapshot(two["snapshot"]),
                    bool(proof["host_exit"])], p.out / "interruption-observer.json",
                   p.out / "recover-once.json", p.out / "recover-twice.json", b / "chain.jsonl", report,
                   start=p.start)


def writer_and_tree(run):
    p = run.new("T05/writer-busy").prepare()
    competing = []

    def try_second(_):
        tip = raw_tip(p.path)
        for op, opts in [("run", []), ("recover", []),
                         ("approve-test", ["--as", "deployment-owner", "--plan", p.plan["plan"]])]:
            result = p.call(op, *opts, requests=[R1] if op == "run" else [], expected=3, label="second-" + op)
            competing.append(error_of(result))
            need(len(result) == 1 and raw_tip(p.path) == tip, "second principal changed a live project")
        need(p.status()["tip"] == tip, "read-only observer failed")

    frames, _ = p.interrupt("intent", [R1], on_gate=try_second)
    bundle, _, verified = checked(p, "t05-writer-busy")
    run.record("T05.writer-busy", [["PROJECT_BUSY"] * 3, 1, ["OK"], DONE],
               [competing, count(frames), receipts(frames), snapshot(frames[-1])],
               *(p.out / ("second-" + name + ".json") for name in ["run", "recover", "approve-test"]),
               p.out / "interruption.json", bundle / "chain.jsonl", verified, start=p.start)
    for point in ("staged", "committed"):
        name = "nested-" + point
        p = run.new("T05/" + name, with_providers(extra("nested")), True).prepare()
        p.preserve("baseline")
        frames, observed = p.interrupt(point, [invocation("nested")])
        p.preserve("interrupted")
        anchor = run.checkpoint(p, "t05-" + name + "-before")
        n = 2 if point == "staged" else 1
        pre, first, second = recap(p, anchor, ["ABORT_LOCAL"] * n)
        bundle, rows, verified = checked(p, "t05-" + name)
        accepted = [r for r in rows if r["phase"] == "ACCEPT"]
        parent, child = accepted
        need(len(observed["plugin_exits"]) == 2 and child["parent"] == parent["request"] and
             len(pre["pending"]) == n and load(anchor) == observed["confirmed_tip"], "nested barrier")
        expected_order = [a["request"] for a in reversed(accepted[:n])]
        aborts = [r for r in rows if r["phase"] == "ABORT"]
        for r in aborts:
            need(all(r["budget"][k] == child["budget"][k] for k in ("calls", "bytes", "deadline")),
                 "recovery replenished root budget")
            need(r["budget"]["depth"] == (1 if r["parent"] else 0), "changed depth at recovery")
        expected_state = NEW if n == 2 else [8, FINAL, 1, 0, 0, 0]
        run.record("T05." + name, [2, expected_order, expected_state, 2 - n],
                   [count(frames), [r["request"] for r in first["resolved"]], snapshot(second["snapshot"]),
                    sum(r["phase"] == "COMMIT" for r in rows)], p.out / "interruption-observer.json",
                   p.out / "recover-once.json", p.out / "recover-twice.json", bundle / "chain.jsonl",
                   verified, start=p.start)


def lost_confirmation(run):
    p = run.new("T05/confirmation").prepare()
    p.preserve("baseline")
    frames = p.call("run", "--fault", "confirm", lab=True, requests=[R1], expected=4, label="confirmation-lost")
    p.preserve("interrupted")
    anchor = run.checkpoint(p, "t05-confirmation-interrupted")
    before, one, _ = recap(p, anchor, [])
    need(snapshot(before) == [8, FINAL, 1, 0, 0, 0] and one["snapshot"]["event_count"] == 1, "lost transaction")
    retry = p.call("run", requests=[R1], label="retry")
    b, rows, verified = checked(p, "t05-confirmation")
    committed = [r for r in rows if r["phase"] == "COMMIT"]
    need(len(committed) == 1 and committed[0]["seq"] == load(anchor)["seq"]
         and trace(retry, "receipt")[0]["commit_ref"] == committed[0]["seq"], "confirmed effect not recovered")
    run.record("T05.confirmation", ["AUDIT_UNAVAILABLE", [], 1, ["REPLAYED"], 0, DONE],
               [error_of(frames), receipts(frames), count(frames), receipts(retry), count(retry), snapshot(retry[-1])],
               p.out / "confirmation-lost.json", p.out / "recover-once.json", p.out / "recover-twice.json",
               p.out / "retry.json", b / "chain.jsonl", verified, start=p.start)


def chain_faults(run):
    import json
    import shutil
    source = run.new("T05/chain-baseline").prepare()
    source.call("run", requests=[R1])
    original = source.preserve("valid")
    anchor = run.checkpoint(source, "t05-chain")
    tip = load(anchor)
    for kind, code in [("damaged", "BROKEN_CHAIN"), ("torn", "BROKEN_CHAIN"),
                       ("tail", "TAIL_CONFLICT"), ("checkpoint", "CHECKPOINT_CONFLICT"),
                       ("gap", "BROKEN_CHAIN"), ("authority", "AUTHORITY_CONFLICT")]:
        p = run.new("T05/chain-" + kind)
        shutil.copytree(original, p.path)
        target = p.path / "audit.sqlite"
        with closing(sqlite3.connect(target)) as db, db:
            n = tip["seq"]
            raw, = db.execute("SELECT raw FROM journal WHERE seq=?", (n,)).fetchone()
            if kind == "damaged":
                record = json.loads(raw)
                record["body"]["status"] = "ALTERED"
                db.execute("UPDATE journal SET raw=? WHERE seq=?", (canonical(record), n))
            elif kind == "torn":
                db.execute("UPDATE journal SET raw=? WHERE seq=?", (raw[:-9], n))
            elif kind == "tail":
                db.execute("UPDATE control SET digest=?", ("f" * 64,))
            elif kind == "checkpoint":
                db.execute("DELETE FROM journal WHERE seq=?", (n,))
                db.execute("UPDATE control SET seq=?,digest=?", (n - 1, json.loads(raw)["body"]["prev"]))
            elif kind == "gap":
                db.execute("DELETE FROM journal WHERE seq=8")
            elif kind == "authority":
                db.execute("UPDATE control SET authority=?", (b"null",))
        before = p.preserve("defect")
        before_files = snapshot_files(p.path)
        views = []
        for action in ["run", "recover", "status"]:
            frames = p.call(action, "--checkpoint", anchor, expected=4, label="refused-" + action)
            need(not trace(frames, "spawn") and not count(frames) and frames[-1]["diagnostic_only"],
                 "untrusted project started")
            views.append(error_of(frames))
        after = p.preserve("read-only")
        run.record("T05.chain-" + kind, [[code] * 3, True, True],
                   [views, before_files == snapshot_files(p.path), snapshot_files(before) == snapshot_files(after)],
                   original / "audit.sqlite", before / "audit.sqlite", after / "audit.sqlite",
                   p.out / "refused-run.json", p.out / "refused-recover.json", p.out / "refused-status.json",
                   start=p.start)
