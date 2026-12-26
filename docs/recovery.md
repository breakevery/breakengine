# Recovery runbook and BE-001 report

[简体中文](recovery.zh-CN.md)

Run `.\tools\foundation.cmd recovery --offline --jobs 2`. The controller creates a new disposable project and holds a process handle for each child. It records the actual dispatch and staged return, checks the SQLite tip through a separate read-only connection and terminates the host while it waits for a barrier response. There is no timing guess.

## Read the primary evidence

| Under `evidence/<run-id>/recovery/` | Observation |
|---|---|
| `grant.json`, `requests.jsonl`, `invocation.json` | The exact plan and test grant, the three inputs and the first two receipts. |
| `dispatches.json` | R1, R2 and R3 have 1, 0 and 1 business dispatches. Handshake traffic is excluded. |
| `interruption-observer.json` | R3 returned a patch at the staged barrier. Intent 23 was the last confirmed position. The host exited with code 1 and the observed child handle signaled termination. |
| `pending-bundle/`, `before-restart/` | q22 pending. No receipt or event for R3. State remains at version 8. |
| `restart-1.json` and `restart-2.json` | ABORT_LOCAL on q22 at 24, SESSION_ABORT at 25. No redispatch. A second process finds no work or tip change. |
| `recovery.json`, `bundle/` | Final READY at version 8 with speed 2, velocity, position and total hits zero. One event, one delivery, no pending or review items. |

The numbers describe the fixed sample. Production code never pads a chain to reach a particular position. The trusted test observer retains `recovery-before.json` and `recovery.json` separately under `checkpoints/<run-id>/`. The latter matches records 1 through 25 of the original run. It is a local reference with the same machine's trust boundary.

## Response matrix

| Last fact | Safe action | Evidence |
|---|---|---|
| Audit off or OPEN failed | Keep admission closed. Report the unobserved interval as unknown. No business instance should start. | T04.disabled, T04.sqlite-open |
| ACCEPT insert rolled back | No durable acceptance and zero dispatch. Preserve the database and failure diagnostic. | T05.accept |
| ACCEPT only | Append ABORT_BEFORE_INTENT to the original request. Do not invoke a handler. | T05.intent, T05.accepted |
| Local-only INTENT, failed COMMIT or staged result | Confirm the provider has only managed local effects. Append ABORT_LOCAL and retain the old state. | T05.local-copy, T05.commit |
| Unknown external effect | Preserve the operation identity. Mark PENDING_REVIEW and prevent blind retry. A human must reconcile the target independently. | T05.external, T05.external-retry |
| Commit stored, confirmation or reply lost | Rebuild from the durable commit. A permitted retry references the original result, with zero new dispatches. | T05.confirmation, T09.disconnect |
| Broken, torn, missing or conflicting evidence | Stop writes, preserve raw copies, record the exact failure and compare the independent checkpoint. Do not truncate or manufacture an INIT. | T05.chain-*, T06 |
| Live revocation or process failure | Recheck authorization before a protected write. Withdraw failed registrations and block the session if required. | T07, T08 |

## Rehearse again from the preserved copy

Use a successful main recovery run and the regular build from `demo` or `recovery`. Confirm the source path and independent checkpoint belong to the same run. These commands address only a fresh copy of the synthetic project. Stop on any unexpected error.

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/before-restart/audit.sqlite" } | Sort-Object Name -Descending | Select-Object -First 1).Name
$bin = if ($env:CARGO_TARGET_DIR) { Join-Path $env:CARGO_TARGET_DIR debug } else { "target\debug" }
$hostExe = Join-Path $bin breakengine.exe
$copy = Join-Path ([IO.Path]::GetTempPath()) ("be-test-copy-" + [guid]::NewGuid().ToString("N"))
Copy-Item -LiteralPath "evidence/$run/recovery/before-restart" -Destination $copy -Recurse
$opts = @("--project", $copy, "--checkpoint", "checkpoints/$run/recovery-before.json")
& $hostExe status @opts
& $hostExe recover @opts
& $hostExe recover @opts
& $hostExe export @opts --out (Join-Path $copy bundle)
.\tools\verify.cmd --bundle (Join-Path $copy bundle) --checkpoint "checkpoints/$run/recovery-before.json"
```

The new recovery records have their own timestamps. Compare the resulting state and phases. The preserved pre-restart anchor covers only 1–23 on this new branch. Its later tail correctly remains unknown. A checkpoint from the first recovered branch cannot authenticate the new suffix.

SQLite failures include real AFTER INSERT rollback triggers and a test adapter that withholds confirmation after the real transaction. The external target is simulated in memory. Neither the triggers nor host termination measure hardware power loss or prove that a remote service acted. See the [threat model](security-model.md) and [audit proposal](adr/0006.md).
