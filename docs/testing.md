# Acceptance matrix and evidence index

[简体中文](testing.zh-CN.md)

Start with the [pre-implementation plan](progress/test-plan.md) and [machine-readable inventory](../tests/requirements.json). Each case has its own name, expected and observed values, command indices, exit codes and relative paths in `results.json`. Negative tests must match the intended diagnostic. Only a complete `check` scores M3.

| Stage | Checks | Evidence |
|---|---:|---|
| M0 | 8 | Formatting, resolved graph, sources and licenses, clean build, Clippy, workspace discovery, K10 negatives and fixed bytes. |
| M1 | 2 | Demonstration and the five original black-box regressions. |
| M2 | 3 | Three-request run, two recovery processes and a new build in an empty path with Chinese characters and spaces. |
| G1 | 111 | Ten groups below. Combine each group and short name with a dot, as in `T03.child-scope`. |
| M3 | 5 | Public sample, independent report reader, paired documentation and CI rules, sensitive-pattern scan, complete proof inventory. |

The [controller](../tools/foundation.py) sequences [contract cases](../tools/g1.py) and [storage faults](../tools/faults.py). [Workspace checks](../tools/quality.py) verify Rust test names, pass and ignore counts. Cargo tests never call the controller. The 129 checks include aggregates. Nested Rust and black-box tests are counted only within their group. Review inventory changes independently.

<a id="t01"></a>

### T01 · Activation and conflicts (6)

Hold a live instance at ACCEPT. Resolve five invalid plans in separate processes. Verify exact paths, no candidate spawn, unchanged journal and registry, then an empty registry after close.

`valid` · `duplicate` · `cycle` · `schema` · `isolation` · `incompatible`

<a id="t02"></a>

### T02 · Request and response schemas (4)

Match receipts to request IDs and phase records. Bad arguments dispatch zero times. A malformed patch reaches the host but changes no state. Exercise duplicate keys, line bounds, derived fields and redaction.

`success` · `input` · `output` · `transport`

<a id="t03"></a>

### T03 · Scope and delegated budget (14)

Remove grant layers separately. Follow the same root through local child calls and event continuation. Confirm that a committed child advances the version before the parent tries to commit.

`no-approval` · `declaration` · `approval` · `policy` · `ceiling` · `target` · `bytes` · `time` · `child-scope` · `depth` · `calls` · `child-commit` · `event-budget` · `event-scope`

<a id="t04"></a>

### T04 · Mandatory audit (6)

Reject a disabled journal before initialization. Test a failed OPEN with both a lab adapter and a SQLite transaction abort. Distinguish successful, refused and failing handlers.

`disabled` · `unavailable` · `success` · `denial` · `handler-failure` · `sqlite-open`

<a id="t05"></a>

### T05 · Persistence and restart (18)

Use a new database per injection. Check transaction rollback, lost acknowledgment, uncertain external effects, a competing writer, corruption and nested interruption before and after child commit. Keep the original and both recovery observations.

`accept` · `intent` · `commit` · `accepted` · `intent-only` · `local-copy` · `external-retry` · `external` · `confirmation` · `chain-damaged` · `chain-torn` · `chain-tail` · `chain-checkpoint` · `chain-gap` · `chain-authority` · `writer-busy` · `nested-staged` · `nested-committed`

<a id="t06"></a>

### T06 · Independent replay (27)

Run the reader alone against write-denied copies. For each mutated export require the exact diagnostic, first position and exit code. Recomputed chains with changed semantics must still fail. Differentiate internal consistency from tail coverage.

`d1` · `exp1` · `independent` · `changed` · `gap` · `order` · `semantic` · `business` · `unknown` · `torn` · `truncated` · `unanchored-prefix` · `prefix-coverage` · `state` · `receipt` · `event` · `missing` · `previous` · `budget` · `false-denial` · `forged-status` · `grant` · `type` · `checkpoint-inside` · `wrong-checkpoint` · `metadata` · `duplicate-key`

<a id="t07"></a>

### T07 · Authority and live changes (16)

Try self-approval and forged output. Change the plan, image, grant lifetime or epoch. Pause after intent and after staging. Read by request ID under restricted policy and after revocation. Verify preflight changes with the same plan hash.

`self-example.ball` · `self-ai` · `plugin-wire` · `target` · `plan` · `image` · `before-dispatch-next` · `before-dispatch` · `in-flight-next` · `in-flight` · `in-flight-plan` · `in-flight-image` · `expiry` · `plan-lifecycle` · `read-live` · `read-revoked`

<a id="t08"></a>

### T08 · Process failure (7)

Observe the instance, PID, handshake, failure reason, actual exit and residual registry. Optional failure permits declared degradation. A mandatory failure prevents further command processing.

`optional` · `required` · `timeout` · `oversize` · `wire` · `active-crash` · `active-timeout`

<a id="t09"></a>

### T09 · Retries and notifications (10)

Retry after restart and after later commits. Simulate a lost receipt with a held process handle. Verify original version and commit reference, conflict detection, event IDs and deferred delivery after reauthorization.

`same` · `different` · `stale` · `recheck-scope` · `recheck-read` · `advanced` · `disconnect` · `redelivery` · `delivery-recheck` · `outbox`

<a id="t10"></a>

### T10 · Host replacement (3)

Run the same approved prefix, binary and R1/R2 inputs under SQLite and an independent in-memory journal. Verify both exports. Compare normalized bodies and receipts, confirm the substitute never advanced the SQLite tip. See architecture/dual-host.json.

`real` · `replacement` · `order`

## Later obligations

These untested obligations follow R2 chapter 18. The definitive wording, numeric thresholds and platforms await verification. All ten are excluded from G1.

<a id="t11"></a>

### T11 · Snapshot determinism

Three restarts of 1,000 steps and first divergence after an input change.

<a id="t12"></a>

### T12 · Event pressure

Backlog, lost delivery, subscription revocation and recursive event budgets.

<a id="t13"></a>

### T13 · Model correction loop

Two auditable real-model attempts including a corrected result and budget stops.

<a id="t14"></a>

### T14 · AI authority

External actions, generated plug-in approval and sensitive-material export tests.

<a id="t15"></a>

### T15 · External conformance tool

An independent example project must expose undeclared capabilities with actionable diagnostics.

<a id="t16"></a>

### T16 · Preview substitution

Compare preview and headless output and roll back an incompatible replacement.

<a id="t17"></a>

### T17 · CLI and GUI parity

Use the same actor, decisions, state and exportable audit references across front ends.

<a id="t18"></a>

### T18 · Preflight choices

Unsupported modes, offline conflicts and new write access must require explicit choices.

<a id="t19"></a>

### T19 · Offline authoring

Demonstrate complete open, edit, save, verify and export without account or model.

<a id="t20"></a>

### T20 · Domain replay

Separate user-operated and boundary-crossing ball runs. Check hits at steps 120 and 242, reset at 122 and the 245 to 240 clamp at step 35 in the speed-7 case.
