# Architecture and ownership

[简体中文](architecture.zh-CN.md)

The command path has two boundaries. Only the kernel orders managed transitions. Only the adapter obtains operating system handles. The plug-in runs in a separate process and proposes a scalar patch over a pipe.

| Package | Owns | Imports inside the workspace |
|---|---|---|
| [host-api](../crates/host-api/src/lib.rs) | Typed values, errors, confirmation positions, Codec, Platform and Journal capabilities | None |
| [breakengine-core](../crates/core/src/lib.rs) | Resolution, registration, policy, causal context, state projection and replay | host-api |
| [breakengine-cli](../hosts/cli/src/entry.rs) | Deployment fixture, process adapter, codec, SQLite and CLI | core and host-api |
| [ball](../plugins/ball/README.md) | Configuration rules and the process responder | None |
| [contract-tests](../tools/contract-tests/Cargo.toml) | Lab host, fault provider and explicitly registered integration tests | CLI, core and host-api |

The [independent verifier](../tools/verify/README.md) uses only Python's standard library. The Python controller launches it as a separate process. Neither the host nor the reader imports the controller.

## Startup and publication

The test administrator creates a new project from a bounded manifest. Resolution validates schemas, versions, required dependencies and duplicate command names. A depth-first walk over stable instance order reports complete dependency paths. The lock includes the requested policy, order, target and artifact hashes. No plug-in executes during preflight.

Replay the journal from INIT and match the stored lock, manifest and any external checkpoint. The first session record must be confirmed before LOAD_INTENT. For each required activation, check authorization and artifact identity and complete a bounded handshake. Stage commands privately. Publish the set only after READY is durable. On failure, retire dependents, stop already started providers in reverse order and clear registrations. Optional failures are explicit degraded results.

## One accepted request

```mermaid
sequenceDiagram
    participant C as CLI
    participant K as Core
    participant J as SQLite
    participant P as AppContainer
    C->>K: invoke
    K->>J: ACCEPT
    J-->>K: position
    alt outside scope
        K->>J: DENY
        J-->>K: position
        K-->>C: SCOPE_DENIED
    else authorized
        K->>J: INTENT
        J-->>K: position
        K->>P: bounded request
        P-->>K: staged patch
        K->>J: check authority and COMMIT
        J-->>K: position
        K-->>C: receipt
        C->>K: poll
        K->>J: check subscription and DELIVER
        J-->>K: position
        K-->>C: notification
    end
```

The diagram omits startup and error recovery. ACCEPT records identity and receipt of input. Validation, authorization, retry lookup and expected version comparison follow in that order. No database transaction spans a plug-in invocation. A child can commit before its parent, causing a stale parent to fail. Every branch shares a budget for the root call. Recovery resolves later child intents first and retains the most recent root consumption.

A COMMIT record carries the projected state, version, result, key binding and event. SQLite persists that record and updates its control row inside one transaction. Replay reconstructs indexes without an independently writable projection. Delivery runs after the synchronous responses. The subscriber must still be authorized. A stable event ID lets the receiver detect redelivery.

## State and simulation boundary

[Mechanisms](../crates/core/src/mechanisms.rs) registers a bounded scalar layout. A patch cannot create fields or change a field type. Hash the canonical authoritative state, excluding transient observations. An explicit logic clock offers up to 64 named deterministic streams per step. The sample is the first 64 bits of a SHA-256 digest over the canonical stream identifier, seed, step and draw number, interpreted in big-endian order. The stream is for reproducible simulation only. No operating system time or implicit draw advances a logical step.

The configuration exercise deliberately performs no simulation step. It has no renderer, collision loop or model. Full snapshot replay belongs to [T11](testing.md#t11). [ADR 0007](adr/0007.md) records the missing evidence.

## What the host replacement establishes

T10 seeds a second, volatile Journal with the same approved prefix. Both use the same core, real executable and process carrier. The substitute writes only its own suffix. The observer checks the SQLite tip did not change, then runs SQLite with the same inputs. Compare every body after removing host ID, timestamp, previous digest and absolute budget deadline. Envelope and tip digests and process IDs also vary. Require identical receipts, stage order and state. The experiment covers the storage seam on Windows. Other platforms need separate implementations and tests.
