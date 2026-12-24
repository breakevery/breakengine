"""Fixed BE-001 runs. Every branch has its own SQLite project."""
from harness import (FINAL, INITIAL, REQUESTS, R1, R2, R3, action_names, chain, json_file,
                     lines, load, need, request_bytes, trace)


def snapshot(s):
    return [s["version"], s["state"], s["event_count"], s["delivered"], len(s["pending"]), len(s["review"])]


def preliminary(run, name):
    project = run.new(name).prepare(approve=False)
    grant = project.approve()
    need(grant["rights"] == ["state.write:scene/draft/ball"] and grant["commands"] == [R1["command"]],
         "grant broader than fixed example")
    json_file(project.out / "grant.json", grant)
    requests = REQUESTS if name == "recovery" else [R1, R2]
    (project.out / "requests.jsonl").write_bytes(request_bytes(requests))
    frames = project.call("run", requests=(R1, R2), label="invocation")
    receipts = trace(frames, "receipt")
    dispatch = trace(frames, "dispatch")
    returned = trace(frames, "returned")
    starts = trace(frames, "spawn")
    exits = trace(frames, "exit")
    need(len(starts) == len(exits) == 1 and starts[0]["capabilities"] == 0 and
         starts[0]["pid"] == exits[0]["pid"] and exits[0]["reaped"] and exits[0]["exit_code"] == 0,
         "production process lifecycle")
    need(len(receipts) == 2 and len(dispatch) == len(returned) == 1 and
         dispatch[0]["request"] == returned[0]["request"] == receipts[0]["request"]
         and returned[0]["op"] == "stage", "host-side dispatches")
    need(receipts[0]["status"] == "OK" and receipts[0]["result"] == {"speed": 2}
         and receipts[1]["status"] == "SCOPE_DENIED" and receipts[1]["result"] is None,
         "example receipts")
    need(len(trace(frames, "notification")) == 1 and frames.index(receipts[0]) <
         frames.index(trace(frames, "notification")[0]), "notification must follow success")
    need(snapshot(frames[-1]) == [8, FINAL, 1, 1, 0, 0], "example state")
    return project, frames


def prove_primary(run, project, frames, bundle, interruption=None):
    name = project.out.name
    final = load(bundle / "state.json")
    receipts = lines(bundle / "receipts.jsonl")
    rows = chain(bundle)
    main = trace(frames, "receipt")
    need(main == receipts[:2], "front-end receipts do not match durable outcomes")
    ids = [r["request"] for r in receipts]
    dispatch = trace(frames, "dispatch") + (interruption["dispatches"] if interruption else [])
    counts = [sum(d["request"] == rid for d in dispatch) for rid in ids]
    phases = [action_names(rows, rid) for rid in ids]
    positions = [r["audit_ref"] for r in receipts]
    observed = dict(dispatches=counts, phases=phases, snapshot=snapshot(final),
                    receipts=[r["status"] for r in receipts])
    expected = dict(dispatches=[1, 0], phases=[["ACCEPT", "INTENT", "COMMIT"], ["ACCEPT", "DENY"]],
                    snapshot=[8, FINAL, 1, 1, 0, 0], receipts=["OK", "SCOPE_DENIED"])
    if interruption:
        expected["dispatches"].append(1)
        expected["phases"].append(["ACCEPT", "INTENT", "ABORT"])
        expected["receipts"].append("ABORT_LOCAL")
    proof = project.out / "dispatches.json"
    json_file(proof, dict(counts=counts, observations=dispatch, requests=ids,
                          terminal_positions=positions, phases=phases))
    need(sum(counts) == len(dispatch) and len(set(ids)) == len(ids), "dispatch attribution")
    need(load(bundle / "initial.json") == {"state": INITIAL, "version": 7}, "initial conditions")
    need([r["input"] for r in rows if r["phase"] == "ACCEPT"] == REQUESTS[:len(ids)], "fixed request contents")
    need(all(r["state"] == FINAL and r["version"] == 8 for r in rows[positions[0] - 1:]), "unexpected state drift")
    anchor = run.checkpoint(project, name)
    verified, verified_file = run.verify(bundle, name + "-anchored", anchor, isolated=True)
    no_ref, internal_file = run.verify(bundle, name + "-internal", isolated=True)
    need(verified["computed"] == final and verified["checkpoint_coverage"] == [1, len(rows)] and
         verified["tail_coverage"] == "matches_supplied_checkpoint" and verified["unresolved"] == []
         and not verified["missing_attachments"] and verified["business_replay"] == "recomputed",
         "anchored proof")
    need(no_ref["tail_coverage"] == no_ref["checkpoint_coverage"] == "unknown" and
         no_ref["computed"] == final, "unanchored proof")
    prefix = "M2" if interruption else "M1"
    run.record(prefix + ".business", expected, observed, proof, bundle / "chain.jsonl", verified_file,
               internal_file, project.out / "invocation.json", start=project.start)
    return verified


def demo(run):
    project, frames = preliminary(run, "demo")
    bundle = project.export()
    prove_primary(run, project, frames, bundle)
    return project


def recovery(run):
    project, frames = preliminary(run, "recovery")
    project.preserve("before-interruption")
    third, observer = project.interrupt("staged", [R3])
    need(len(trace(third, "dispatch")) == len(trace(third, "returned")) == 1 and
         not trace(third, "notification"), "uncommitted call visibility")
    project.preserve("before-restart")
    anchor = run.checkpoint(project, "recovery-before")
    before = project.status()
    need(load(anchor) == observer["confirmed_tip"] == before["tip"], "last durable intent")
    rid = observer["barrier"]["context"]["request"]
    need(before["pending"] == [rid] and snapshot(before) == [8, FINAL, 1, 1, 1, 0], "uncommitted state visible")
    prerecovery = project.export("pending-bundle")
    prior, _ = run.verify(prerecovery, "recovery-pending", anchor)
    need(prior["unresolved"] == [rid] and prior["computed"] == before, "pending request identification")
    report1 = project.call("recover", "--checkpoint", anchor, label="restart-1")[-1]
    after1 = project.status()
    project.preserve("after-first")
    report2 = project.call("recover", "--checkpoint", anchor, label="restart-2")[-1]
    after2 = project.status()
    project.preserve("after-second")
    need(report1["before"] == before["tip"] and report1["after"] == after1["tip"]
         and report2["before"] == report2["after"] == after1["tip"] and after1 == after2,
         "second recovery altered durable state")
    need(len(report1["resolved"]) == 1 and report1["resolved"][0]["request"] == rid and
         report1["resolved"][0]["status"] == "ABORT_LOCAL" and report2["resolved"] == []
         and report1["redispatched"] == report2["redispatched"] == 0, "repeated recovery")
    bundle = project.export()
    need(len([b for b in chain(bundle) if b["phase"] == "ABORT"]) == 1, "duplicate abort")
    prove_primary(run, project, frames, bundle, observer)
    summary = dict(request=rid, observation=observer, before=before, first=report1, second=report2,
                   stable=after1 == after2, scope="host process interruption only")
    json_file(project.out / "recovery.json", summary)
    run.record("M2.restart", [1, 0, True, True, 0],
               [len(report1["resolved"]), len(report2["resolved"]), after1 == after2,
                bool(observer["host_exit"]), after2["state"]["total_hits"]],
               project.out / "recovery.json", project.out / "restart-1.json", project.out / "restart-2.json",
               project.out / "interruption-observer.json", start=project.start)
    return project
