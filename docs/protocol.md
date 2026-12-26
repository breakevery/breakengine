# CLI, process messages and receipts

[简体中文](protocol.zh-CN.md)

These are experimental contracts. [ADR 0004](adr/0004.md) covers identity and retries, [0006](adr/0006.md) the exact audit format, and [0008](adr/0008.md) compatibility. Use [development](development.md) for a complete PowerShell session.

## Administrative CLI

The native entry is `breakengine.exe <action> --project <temporary-directory>`. Use a new `be-test-*` directory under the process TEMP root. Options are key/value pairs. The deployment defaults to the stored manifest and the sibling `ball.exe`. `--manifest` and `--plugin` select explicit inputs for preflight and testing. Supplied checkpoints must match project, segment, sequence and hash.

| Action | Behavior |
|---|---|
| `init-test` | Create the directory, journal, initial record, manifest copy, lock and writer lease. Refuse an existing directory. |
| `plan` | Return resolved order, plan and image digests, difference, grant status and requested isolation. Never execute the provider. |
| `approve-test --as deployment-owner --plan <digest>` | Grant the exact plan for 1–3,600,000 ms via `--ttl-ms`, default one hour. Disposable project only. |
| `revoke-test --as deployment-owner` | Disable the grant and advance its epoch, including during a running session. |
| `run` | Start a session, read a bounded JSON Lines stream, return receipts, drain notifications at EOF and close. |
| `status` | Administrative snapshot. `--request <id>` asks for an individual terminal receipt and enforces current read rights. |
| `export --out <new-directory>` | Write the seven read-only verification inputs. Existing destinations are refused. |
| `recover --checkpoint <external-file>` | Reconcile open requests in a fresh process. The checkpoint is optional. See the [recovery guide](recovery.md). |
| `doctor` and `vector-d1` | Project-free platform probe and byte-for-byte historical vector output, respectively. |

A disabled `--audit` setting is refused. The test barrier options accepted, intent, staged and committed suspend progress until a controller sends `go` on a new line or terminates the host. `--delivery manual` leaves the outbox undrained. `--delivery redeliver` also asks for duplicate notices. `--follow <event-id>` invokes a child only with a delivered event, valid subscription and existing causal context. Instrumented faults and substitute storage are confined to `be-lab.exe`.

## Business input

```json
{"command":"scene.ball.set@1","key":"draft-ball-008","expected_version":7,"args":{"target":"scene/draft/ball","speed":2}}
```

One UTF-8 JSON value per line, up to 8,192 bytes including terminator and at most 64 values in a session. The host rejects duplicate keys, floating-point values and malformed syntax. These and non-objects receive TRANSPORT entries. A well-framed object receives a host-generated request ID and durable ACCEPT before schema validation. Unknown or sensitive structures retain a digest and redaction marker. Never send secrets.

The four fields are exact. The key is 1–96 ASCII letters, digits, dots, underscores or hyphens. The expected version is a nonnegative signed 64-bit integer. The target is a slash-separated resource of at most 192 bytes with no empty, dot or dot-dot components. This sample authorizes only `scene/draft/ball`. Speed is an integer from 1 to 1,000,000 inclusive. No actor or grant is accepted from input.

## Process wire 1

Each illustrated line below represents one frame body. On the wire, prefix each body with a four-byte little-endian unsigned length from 1 through 16,384. There is no line separator in the protocol. The host validates the reply's exact wire version, identity or request reference and output shape.

```jsonl
{"wire":1,"op":"activate","id":"example.ball","version":"0.1.0","commands":["scene.ball.set@1"]}
{"wire":1,"op":"ready","id":"example.ball","version":"0.1.0","commands":["scene.ball.set@1"]}
{"wire":1,"op":"invoke","request":"q8","command":"scene.ball.set@1","args":{"target":"scene/draft/ball","speed":2},"state":{"phase":"READY","speed":1,"v":0,"x":0,"total_hits":0}}
{"wire":1,"op":"stage","request":"q8","patch":{"speed":2}}
{"wire":1,"op":"stop"}
{"wire":1,"op":"stopped"}
```

Activation has a 2,000 ms limit, invocation takes the smaller of 2,000 ms and the remaining root budget, and shutdown RPC has a 1,000 ms limit. Invalid lengths, closed pipes and timeouts fail the instance. A returned patch must match the input projection. It remains private until confirmed. The lab's child reply re-enters the same bus with a narrower context.

## Interpret outcomes

The CLI emits JSON Lines. Use `kind` to distinguish process lifecycle, dispatch, returned, receipt, notification, snapshot and error frames. A receipt's `audit_ref` names its terminal record. `commit_ref` either names the original commit or is null. `version` is current, while `result_version` describes the returned result. See the [three real receipts](../samples/be-001/bundle/receipts.jsonl).

| Result | Consequence |
|---|---|
| OK, REPLAYED | One durable change, or a read of the original result with its own acceptance and replay records. |
| INVALID_INPUT, SCOPE_DENIED, KEY_CONFLICT, VERSION_CONFLICT | Check the receipt phase. A denial has no intent. A concurrent change may cause a version failure after dispatch. |
| INVALID_OUTPUT, HANDLER_FAILED, AUTH_CHANGED | No managed commit. Look up the intent and reason. |
| ABORT_BEFORE_INTENT, ABORT_LOCAL, PENDING_REVIEW | Recovery classified the interruption. Unknown external effects block blind retries. |

Native exit 0 indicates command processing completed. A business denial can still appear in receipts. Exit 2 covers usage, 3 a deployment or policy error, 4 audit, continuity or recovery failures, and 5 interrupted transport. The Windows controller observes exit 1 when deliberately killing the host. [Verifier codes](../tools/verify/README.md) use a separate convention.
