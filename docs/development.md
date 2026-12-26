# Building and operating the local test host

[简体中文](development.zh-CN.md)

[Quick start](../README.md) · [CLI protocol](protocol.md) · [Diagnostics and recovery](recovery.md)

## Prepare once while connected

Use Windows x64 on NTFS with the MSVC x64 C++ toolset and an installed Windows SDK. Install Python 3.11+ including sqlite3, Git if cloning, and Rustup for the MSVC host. PowerShell uses the native programs directly. The machine used for development had Windows 11 build 26300, MSVC 14.52, SDK 10.0.26100 and Python 3.12.14. The minimum Windows build is unverified.

```powershell
git clone -b foundation/be-001-g1 https://github.com/breakevery/breakengine.git
Set-Location breakengine
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

An archive containing the same tree also works. Extract to an empty local folder with a short writable path. The directory holding `Cargo.toml` is the repository root. The controller expects the crate archives and extracted registry in the same Cargo home. Retain `Cargo.lock`. [Dependency audit](dependencies.md) describes what will be compared.

The launcher can use `.local/python/Scripts/python.exe` and `.local/rustup` with `.local/cargo`. These are local conveniences outside source control. In a PowerShell session with script execution already allowed, dot-source `. .\tools\env.ps1` for direct Cargo commands. The CMD launchers need no policy change. With a normal installation, `python -B tools/foundation.py` also works.

## Offline acceptance

```powershell
.\tools\foundation.cmd doctor --offline --jobs 2
.\tools\foundation.cmd check --offline --jobs 2
```

Verify `missing` is empty. Doctor reads metadata and probes SID derivation and job creation. It cannot establish that an untrusted image ran safely. The actual child token, memory cap, job membership, file access and forced exits are exercised later. Doctor may show `built=false` after check because check uses its own clean, disposable target. Run demo to retain debug executables in the regular target.

CI performs connected preparation separately, then executes this same Python controller. The controller sets `CARGO_NET_OFFLINE=true`, `RUSTUP_AUTO_INSTALL=0` and disables incremental compilation. The required Cargo operations are shown below for individual diagnosis. The complete result also requires the controller's independent process tests.

```powershell
cargo fmt --all -- --check
cargo metadata --format-version 1 --all-features --locked --offline
cargo build --workspace --locked --offline --jobs 2
cargo clippy --workspace --all-targets --all-features --locked --offline --jobs 2 -- -D warnings
cargo test --workspace --all-features --locked --offline --jobs 2
```

## Inspect the test deployment manually

First run `.\tools\foundation.cmd demo --offline --jobs 2`. This creates the debug binaries, including `ball.exe` beside the host. The example below uses a fresh, single-use test directory. No option selects a persistent user project.

```powershell
$bin = if ($env:CARGO_TARGET_DIR) { Join-Path $env:CARGO_TARGET_DIR debug } else { "target\debug" }
$hostExe = Join-Path $bin breakengine.exe
$project = Join-Path ([IO.Path]::GetTempPath()) ("be-test-manual-" + [guid]::NewGuid().ToString("N"))
$opts = @("--project", $project)
& $hostExe init-test @opts
$preview = & $hostExe plan @opts | ConvertFrom-Json
$preview | ConvertTo-Json -Depth 12
```

Confirm `example.ball`, the single draft permission, the digest of the intended executable, no lock difference and `NO_APPROVAL`. Only for this disposable test fixture, approve that exact preview. The first two lines are R1 and R2. Sending the third line normally would commit a new value, so use the recovery controller to reproduce the interruption.

```powershell
& $hostExe approve-test @opts --as deployment-owner --plan $preview.plan
Get-Content -Encoding UTF8 tests/fixtures/requests.jsonl | Select-Object -First 2 | & $hostExe run @opts
& $hostExe status @opts
& $hostExe export @opts --out (Join-Path $project bundle)
.\tools\verify.cmd --bundle (Join-Path $project bundle)
& $hostExe revoke-test @opts --as deployment-owner
& $hostExe plan @opts
```

Expect `REVOKED` in the final preview. This manual bundle has no independent anchor. Its later revocation is outside the export. The manual project remains under TEMP for inspection. Choose a new project for every repeat.

## Diagnose without weakening a gate

| Symptom | Check |
|---|---|
| Missing compiler, SQLite C build or link failure | Check MSVC x64, SDK libraries, space in TEMP and the target triple reported by rustc. |
| Offline metadata or archive drift | Check the active Cargo home. Re-prepare from the approved lock while connected. Keep mismatched inputs for review. |
| AppContainer failed or access denied at launch | Check the native desktop account, temporary profile creation and job support. A nested sandbox failed with Win32 87 during development. Never disable isolation. |
| Test input cannot be mounted read-only | Use a local NTFS temporary directory with normal owner rights. The isolated reader test verifies actual denial. |
| PROJECT_BUSY | Keep the live writer. Read status, wait for it to close and examine the last checkpoint before any recovery. |
| Missing executable after check | Run demo or a normal locked workspace build. Never reuse a previous run's grant for another binary. |
| Source changed during acceptance | Keep the failing directory and rerun from a stable snapshot. Compare `sources.json` and `environment.json`. |

Every non-doctor run has a new ID. Inspect `results.json` for exact command numbers and expected failure codes. Test inputs, temporary databases and authority files are local. Do not attach the complete output tree to a public issue.
