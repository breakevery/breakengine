# Fixed acceptance inputs and counterexamples

[简体中文](test-plan.zh-CN.md)

The three JSON lines in §4 and appendix A.3 supply the baseline. Individual scope removal, revocation generations and causal delivery checks refine it following R2. Each independent branch starts in a new temporary project. Triples give dispatches, version and total success events.

| ID | Input and transition | Expected |
|---|---|---|
| T01 | Valid activation, duplicate command, dependency cycle | Discover one command. DUPLICATE_COMMAND and DEPENDENCY_CYCLE preserve the original registry and identify the path. |
| T02 | R1, speed 0, malformed result | COMMIT 1/8/1, INVALID_INPUT 0/8/1, INVALID_OUTPUT 1/8/1 |
| T03 | Missing approval, remove each grant layer, child scope escape, recursion, time, count and resource limits | Deny before protected effects, version 7, no events. Budgets never increase. |
| T04 | Audit off or unavailable, success, scope denial, handler error | Zero initialization before audit. COMMIT, DENY, FAIL with 1/0/1 calls and one change. |
| T05 | Fail at acceptance, intent or commit, interrupt local and simulated external work, lose confirmation | AUDIT_UNAVAILABLE with 0/0/1 calls, no false success. Classify abort or review. Confirmed commits read back as 8/1. |
| T06 | Both vectors, edit record, remove middle, truncate tail, replace state, invalid transition, unknown format | Independent encoding and first error. Without a checkpoint the tail is unknown. |
| T07 | Self-approval, changed target, plan or binary, revoke before commit, try again | No protected writes. One in-flight dispatch, zero later. Independently read the current grant. |
| T08 | Optional exit, required startup failure, timeout | Degrade, block or reap. Identify the instance and expose no failed registration. |
| T09 | Restart retry, changed arguments, stale revision, lost receipt and duplicate delivery | Original reference, KEY_CONFLICT, VERSION_CONFLICT and queryable outcome. Zero retry dispatch, 8/1. |
| T10 | Real and substitute hosts run R1 and R2 | Same semantic receipts, state and phases. Dispatch 1/0, version 8 and one event. Direct and transitive K10 diagnostics show paths. |

In the primary run, require dispatches 1, 0 and 1. Kill the host only at the staged-result barrier. First recovery yields ABORT_LOCAL, second produces no new conclusion. Final version 8, speed 2, v 0, READY, x 0, total_hits 0 and one event. Keep retry tests separate.
