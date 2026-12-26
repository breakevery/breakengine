# Transfer and verify a complete run

[简体中文](evidence.zh-CN.md)

A full check produces two private directories. Keep `evidence/<run-id>` and `checkpoints/<run-id>` separate. The first includes original and deliberately broken databases. The second includes reference observations for the test cases. Only the reviewed [synthetic example](../samples/be-001/README.md) is included in source control.

## Inspect the handoff

1. Check the supplied archive digests against a trusted record before extraction. A digest sent alongside a file can detect a transfer error. It cannot establish who produced the file.
2. Extract the source archive into an empty directory and open the `breakengine` folder. Extract the evidence archive there so the full path is `evidence/<run-id>/results.json`. Keep all original names and line endings. Do not merge runs.
3. Only if the reference was obtained independently, place it under `checkpoints/<run-id>` outside the bundle. Select the intended run explicitly when there is more than one. The example selects the latest complete inventory.

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/workspace/inventory.json" } | Sort-Object Name -Descending | Select-Object -First 1).Name
py -3 -I -B tools/verify/report.py --run "evidence/$run" --sources .
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle"
```

Use Python 3.11 or newer. In a prepared local workspace you can replace `py -3` with `.\.local\python\Scripts\python.exe`. Neither reader requires Cargo or a running host. Save any redirected output outside both the evidence directory and the bundle.

## Two independent questions

[report.py](../tools/verify/report.py) checks the file set, SHA-256 values, paths, exit codes, case evidence, group totals and the second build. It compares both lock digests and the reader digest to the source index, checks the offline Cargo commands and reconciles the case ledger with the inventory saved before the last check. For the primary runs it reconstructs dispatch counts from host observations and compares receipts, stages, the interrupted request, both restart reports and the final snapshot.

Pass `--sources` to compare the complete input set and byte digests with a trusted tree, including its test plan. Use an unmodified checkout or source archive. An additional input or an omission in a source directory fails this comparison. Local tools, builds, evidence and historical source attachments are outside the input set. Without this option the source list remains self-reported. A consistent report exits 0, a failed check exits 1 and incorrect usage exits 2. The reader never executes recorded commands. It cannot establish producer authenticity or independent checkpoint coverage.

| Diagnostic | What to compare first |
|---|---|
| `SOURCE_SET`, `SOURCE_DIGEST`, `SOURCE_BINDING` | Exact commit, input list, file bytes, Cargo and Rust toolchain locks, verifier digest. |
| `RUN_PARAMETERS`, `BUILD_LEDGER`, `COMMAND_EXIT` | Environment flags, command sequence and actual exit codes. |
| `DISPATCH_OBSERVATION`, `BUSINESS_RESULT` | Host frames, request IDs and the terminal receipts for each request. |
| `INTERRUPTION_PROOF`, `RECOVERY_PROOF`, `FRESH_RESULT` | Controller observations, pending state, both restarts and the separate project's outcome. |

[main.py](../tools/verify/main.py) checks audit semantics and replays the business result independently. A full sample should yield version 8, speed 2, v 0 and no pending requests. Only a matching independently retained tip gives coverage through position 25. See the [reader guide](../tools/verify/README.md). A perfectly transferred negative sample is still supposed to fail its semantic check.

## Optional offline registry

The local handoff can include a separate `BreakEngine-offline-registry-*.zip`. It contains only locked crate archives and their registry index entries. Treat it as a private build cache. It contains no Rust toolchain, Windows SDK, compiler, credentials or Cargo configuration for the user. Extract it once outside the source directory to a fresh folder. With the pinned tools already available on PATH, set the current shell's `CARGO_HOME` to the extracted `cargo-cache` subdirectory. Run `doctor`, then `check` as described in [development](development.md). In a checkout containing a private `.local/rustup` the controller prefers its matching local cache.

For a failed check preserve both trees. Use the first command whose observed exit differs from its expected exit, the case diagnostics and the authoritative tip. Never replace a mismatched checkpoint using a value read from the package.
