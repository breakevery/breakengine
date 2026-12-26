# BreakEngine · 肇枢

[简体中文](README.zh-CN.md)

A universal graphics engine kernel where everything is a plugin.

Breakevery's **BE-001 and G1 engineering candidate** runs a local command bus, a real Windows plug-in process, a SQLite journal and an independent reader. It demonstrates how a change survives a lost response and how uncommitted work is recovered. Interfaces and ADRs await owner review.

[Documentation](docs/README.md) · [Contract map](BREAKENGINE_CONTRACT.md) · [Process boundary](docs/security-model.md) · [Review checklist](docs/review.md)

## Start in an empty directory

Use native Windows x86-64 with MSVC x64 C++ tools, a Windows SDK, NTFS, Python 3.11+ with sqlite3, and Rust 1.88.0 for `x86_64-pc-windows-msvc`. No GPU, account, graphical session, AI service or external database is required for acceptance. Keep the working directory and TEMP on a local disk. Do not run inside a sandbox that blocks AppContainer creation.

Extract the source archive into an empty folder. Open PowerShell in the folder containing `Cargo.toml`. An example clone for a connected machine is in the [development guide](docs/development.md). Install missing prerequisites and populate the registry **before** disconnecting.

```powershell
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

## Run offline

```powershell
.\tools\foundation.cmd check --offline --jobs 2
```

The launcher prefers a project-local `.local\python` virtual environment, then the Windows Python launcher. The equivalent command with a standard Python installation is `py -3 tools/foundation.py check --offline --jobs 2`. Use `--jobs 1` on memory-constrained machines. No execution policy change is required.

Expect `Evidence: evidence/<run-id>`, individual PASS lines, then a final PASS with the file count. Check `summary.md` or `summary.zh-CN.md` in that directory. The controller verifies the exact test inventory, clean builds, two independent encoders, real terminations, an empty-directory repeat, negative samples and file hashes. A missing test, ignored Rust test, unexpected exit or missing proof fails the command.

| Command in PowerShell | Purpose |
|---|---|
| `.\tools\foundation.cmd doctor --offline --jobs 2` | Inspect tools, cached archives, SDK, job support and output paths. Only a real launch verifies isolation. |
| `.\tools\foundation.cmd demo --offline --jobs 2` | Start with no grant. Explicitly approve the synthetic plan and run R1 and R2. |
| `.\tools\foundation.cmd recovery --offline --jobs 2` | Run all three requests, kill the host at a named barrier, then recover twice. |
| `.\tools\foundation.cmd check --offline --jobs 2` | Run M0 through M3, including [T01–T10](docs/testing.md) and a second build from copied sources. |

## What to inspect

| Request | Business dispatches | Expected outcome |
|---|---:|---|
| R1 · draft speed 2 | 1 | One commit, one queued notification, version 8. |
| R2 · release scope | 0 | SCOPE_DENIED, no intent. |
| R3 · draft speed 3 | 1 | The plug-in returned a patch. The host stopped before commit. Recovery adds ABORT_LOCAL once. |

The final state is READY with `speed=2`, `v=0`, `x=0` and `total_hits=0`. Configuring the speed does not launch the ball. The second recovery adds nothing. See [recovery](docs/recovery.md) for conditions that require manual reconciliation.

## Verify without running the engine

```powershell
.\tools\verify.cmd --bundle samples/be-001/bundle
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/bundle" } | Sort-Object Name -Descending | Select-Object -First 1).Name
.\tools\verify.cmd --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
.\tools\verify.cmd --bundle "evidence/$run/recovery/bundle"
```

For a separate machine, copy the trusted [standalone script](tools/verify/main.py) and all seven files from `recovery/bundle`. Transfer the controller's checkpoint separately, outside the bundle, through a trusted channel. Verify transfer digests. Run `py -3 -I -B main.py --bundle bundle --checkpoint outside.json` from that clean directory and repeat without the checkpoint. Keep output outside the bundle.

Exit 0 means internally consistent. Check unresolved work separately. Exit 1 indicates a mismatch or invalid data. Exit 2 covers missing materials or usage errors. Without an independent checkpoint, tail coverage is unknown, including in the [public sample](samples/be-001/README.md). See [verifier diagnostics](tools/verify/README.md).

If preparation fails, run `doctor` and compare tool versions. If isolation fails, use a supported native session with access to temporary profile creation. Preserve the failed run and use a new directory on retry. See [troubleshooting](docs/development.md) and [security reporting](SECURITY.md). Process interruption was tested. Device power loss, production identity and other operating systems remain unverified.
