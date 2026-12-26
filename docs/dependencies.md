# Dependency and license review

[简体中文](dependencies.zh-CN.md)

[Cargo.lock](../Cargo.lock) pins the build. [dependencies.json](dependencies.json) is the machine-readable inventory of 37 registry packages and the bundled SQLite amalgamation. Each crate has a version, purpose, source, archive digest, license expression, license-file digests, NOTICE search result and any custom-build file digest. The [workspace](../Cargo.toml) declares Apache-2.0 and disables publication. The original [license text](../LICENSE) is preserved.

## Scope

The core may reach only this repository's host-api. Its third-party allowlist is empty. The CLI uses serde and serde_json for strict decoding, sha2 for SHA-256, rusqlite with bundled SQLite for storage and windows-sys for platform calls. The plug-in uses serde_json. The test package uses syn to inspect Rust syntax. The metadata check includes conditional, optional, development and build dependencies.

| Registry declaration as recorded | Packages |
|---|---:|
| MIT OR Apache-2.0 | 26 |
| MIT/Apache-2.0 | 4 |
| MIT | 3 |
| Zlib | 1 |
| Unlicense OR MIT | 1 |
| Apache-2.0 OR BSL-1.0 | 1 |
| (MIT OR Apache-2.0) AND Unicode-3.0 | 1 |

The eight build-script packages are generic-array, libc, libsqlite3-sys, proc-macro2, quote, serde, serde_core and serde_json. SQLite 3.50.2 is recorded by version and source digest separately from its Rust bindings. Consult the [upstream SQLite statement](https://www.sqlite.org/copyright.html) during distribution review.

## Recheck a change

Run the [offline check](development.md). [licenses.py](../tools/licenses.py) resolves the lock against Cargo metadata, hashes the actual cached archives and scans extracted license files. A change in source, missing license, unexpected NOTICE, altered archive or inventory drift fails the check. The current scan found no additional NOTICE-named file in the 37 extracted packages. A filename scan does not determine all distribution obligations.

Before distributing binaries, review the exact target graph, alternate license choices, Unicode data terms, bundled C sources, notices inside other files and the toolchain's runtime terms. Record the decision separately. No release, legal clearance or dependency-policy approval is implied. See [ADR 0002](adr/0002.md).
