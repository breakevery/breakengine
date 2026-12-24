# BreakEngine · 肇枢

[简体中文](README.zh-CN.md)


A universal graphics engine kernel where everything is a plugin.

Breakevery's foundation workspace implements a local, headless command bus, a Windows process adapter, a sample configuration plug-in and an independent verifier. This is an engineering candidate. Approval, interface freeze and release are separate owner decisions.

## Offline quick start

Start in an empty directory. Extract the source checkout there and open PowerShell at the directory containing Cargo.toml. Use Windows x86_64, the MSVC x64 C++ toolset plus Windows SDK, Rust 1.88.0 with rustfmt and Clippy, Python 3.10+ with sqlite3, and an already populated Cargo cache. Use native Windows with AppContainer support. No account, GPU, online model or external database is needed.

Before disconnecting, prepare the exact toolchain and dependency cache once if absent.

```powershell
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

Then run offline. Each action creates its own temporary project. Doctor only reports readiness.

```powershell
py -3 tools/foundation.py doctor --offline --jobs 2
py -3 tools/foundation.py demo --offline --jobs 2
py -3 tools/foundation.py recovery --offline --jobs 2
```

The equivalent command launcher is `./tools/foundation.cmd recovery --offline --jobs 2`. It uses a project-local Python environment when present. The controller also recognizes a local .local/rustup and .local/cargo. No PowerShell execution-policy change is necessary.

A successful recovery prints PASS for M2.business and M2.restart. Confirm dispatches 1, 0 and 1, one event, version 8, speed 2, v 0, no additional hit and no pending request. A process is deliberately terminated at a barrier. This test does not simulate device power loss.

## Independent verification

Move only tools/verify/main.py and the seven files under recovery/bundle to a clean directory. Keep the independently observed checkpoint outside the bundle. Verify file hashes before moving. From this checkout, for the most recent recovery run, use the following commands.

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/bundle" } | Sort-Object Name -Descending | Select-Object -First 1).Name
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle"
```

Exit 0 indicates internal consistency. Inspect unresolved requests and coverage independently. Exit 1 indicates a mismatch or invalid data. Exit 2 indicates missing material or invalid invocation. A complete prefix without an independent reference has unknown tail coverage. Never replace a mismatched checkpoint with a value from the suspect bundle.
