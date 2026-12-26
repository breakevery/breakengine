# Read-only BE-001 example

[简体中文](README.zh-CN.md)

The [bundle](bundle/) contains a real 25-record export from a disposable project with synthetic inputs. No executable, raw database, personal paths or trusted checkpoint are supplied. Copy only these files and the [reader](../../tools/verify/main.py) to reproduce the internal check.

From repository root run `.\tools\verify.cmd --bundle samples/be-001/bundle`. Expect exit 0, `internal=consistent`, `business_replay=recomputed`, zero pending requests and `tail_coverage=unknown`. This is a historical sample. Never reuse its grant or compare its executable digest with a different build.

| Request | Acceptance | Intent | Terminal |
|---|---:|---:|---|
| q8 | 8 | 9 | 10 COMMIT, speed 2 |
| q11 | 11 | none | 12 DENY, SCOPE_DENIED |
| q22 | 22 | 23 | 24 ABORT, ABORT_LOCAL |

Record 25 closes the interrupted session. [State](bundle/state.json), [receipts](bundle/receipts.jsonl) and [events](bundle/events.jsonl) are independent export views checked against the [chain](bundle/chain.jsonl). The [initial state](bundle/initial.json), [manifest](bundle/manifest.json) and [lock](bundle/lock.json) bind the deployment. A bundle by itself cannot establish a real dispatch count. For those observations rerun [recovery](../../docs/recovery.md) and inspect the controller's process evidence.
