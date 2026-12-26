# BreakEngine foundation implementation map

[简体中文](BREAKENGINE_CONTRACT.zh-CN.md)

**Candidate for owner review.** The fixed references are BreakEngine-Charter-v1.1.md chapter 04 for invariants and chapter 05 for interface responsibilities. Appendix A of the engineering brief cites source SHA-256 `d9965816354eb347c8f6c0649a5effbb3d703afefcdd061672dadbd45c964dfe`. The full original awaits verification. See the [source register](docs/history/README.md). This map locates implementation work and gaps. The fixed source governs the wording of the requirements.

## Implementation and evidence

Evidence paths start in a full run's `evidence/<run-id>/` directory. References from T11 onward track later obligations and do not count toward G1.

| ID | Implementation | Representative diagnostics | Tests and evidence | Scope and remaining gaps |
|---|---|---|---|---|
| K01 | [runtime](crates/core/src/runtime.rs) · [store](hosts/cli/src/store.rs) | AUDIT_REQUIRED, AUDIT_UNAVAILABLE | [T04](docs/testing.md#t04) [T05](docs/testing.md#t05) · `T04/sqlite, T05/commit` | A confirmed position gates each transition. Loss of confirmation closes admission. Physical power loss remains untested. |
| K02 | [bus](crates/core/src/bus.rs) · [entry](hosts/cli/src/entry.rs) | INVALID_INPUT, INVALID_OUTPUT | [T02](docs/testing.md#t02) [T12](docs/testing.md#t12) · `T02/schema` | Only invoke can stage a managed patch. Administrative operations and event continuation are separate, bounded paths. No general data handles yet. |
| K03 | [bus](crates/core/src/bus.rs) · [adapter](hosts/cli/src/adapter.rs) | DECLARATION_DENIED, APPROVAL_DENIED, SCOPE_DENIED, SESSION_DENIED | [T03](docs/testing.md#t03) · `T03` | Compare declaration, owner grant, deployment policy, resource and call ceiling. The deployment supports one draft resource. |
| K04 | [audit](crates/core/src/audit.rs) · [codec](hosts/cli/src/codec.rs) | UNSUPPORTED_FORMAT, BODY_HASH | [T06](docs/testing.md#t06) · `workspace/vectors.json, verify` | Keep d1 and exp1 separate. Unknown formats fail verification. No published format or migration contract is claimed. |
| K05 | [runtime](crates/core/src/runtime.rs) · [store](hosts/cli/src/store.rs) | ROOT_REQUIRED, REVOKED, AUTH_CHANGED, READ_DENIED | [T07](docs/testing.md#t07) [T14](docs/testing.md#t14) · `T07` | Owner-only administrative entry, live epoch checks and scope-bound reads. The fixed identity is confined to disposable test projects. Production authentication is open. |
| K06 | [plan](crates/core/src/plan.rs) · [sandbox](hosts/cli/src/sandbox.rs) | DUPLICATE_COMMAND, DEPENDENCY_CYCLE, PLUGIN_TIMEOUT | [T01](docs/testing.md#t01) [T08](docs/testing.md#t08) · `T01/registry, T08` | Publish a registry only after mandatory activations. Retire failed instances and dependents. The real host accepts one fixed sample plan. |
| K07 | [mechanisms](crates/core/src/mechanisms.rs) · [codec](hosts/cli/src/codec.rs) | STREAM_LIMIT, STEP_LIMIT, INVALID_OUTPUT | [T11](docs/testing.md#t11) · `workspace/tests.json, recovery/bundle` | The kernel owns explicit logical steps, named seeded draws, state shape and projection. Configuration leaves step null. Full snapshot replay and divergence diagnosis are pending. |
| K08 | [bus](crates/core/src/bus.rs) · [adapter](hosts/cli/src/adapter.rs) | CHILD_SCOPE_DENIED, CALL_LIMIT, DEPTH_LIMIT, RESOURCE_LIMIT, TIME_LIMIT | [T03](docs/testing.md#t03) [T12](docs/testing.md#t12) · `T03, T05/nested-staged` | Preserve root, depth and remaining budget across descendants, delivery and recovery. Full recursive event scheduling remains open. |
| K09 | [history](crates/core/src/history.rs) · [entry](hosts/cli/src/entry.rs) | KEY_CONFLICT, VERSION_CONFLICT, SUBSCRIPTION_DENIED | [T09](docs/testing.md#t09) [T12](docs/testing.md#t12) · `T09, architecture/dual-host.json` | Return a synchronous receipt after commit. Poll durable notifications separately. One subscriber and explicit duplicate handling are implemented. Backlog policy remains open. |
| K10 | [runtime](crates/core/src/runtime.rs) · [sandbox](hosts/cli/src/sandbox.rs) | K10 forbidden, ISOLATION_UNAVAILABLE | [T10](docs/testing.md#t10) · `architecture` | Resolve actual package identities, scan Rust syntax and compare two journals. The second host shares the Windows process carrier. Other platforms remain unverified. |

## Chapter 05 responsibilities

| Interface | Candidate boundary in this implementation |
|---|---|
| IPlugin | `Plan::resolve` performs read-only preflight. `Platform::start/stop` owns process lifetime. `Runtime::open` stages registrations and publishes them together. |
| ICommandBus | `Runtime::discover/invoke/lookup` filters discovery, admits requests and rechecks access on readback. A `Result<Value>` carries a business receipt or a transport/session failure. |
| IEventBus | `subscribe/unsubscribe/poll/continue_event` handles a single subscriber, durable positions and the original budget. |
| IAuditSink | Internal `write` waits for `Journal::persist(record, operation) -> Result<Position>`. `History::checkpoint` describes the current view. The observer separately retains a reference. |
| IHostAdapter | [host-api](crates/host-api/src/lib.rs) exposes Codec, Platform and Journal. OS handles, paths and artifact reads remain in the host. |
| IAIPlugin | G1 includes no runtime model. An actor named ai appears only in the negative administrative test. |

[Messages and errors](docs/protocol.md) · [Architecture](docs/architecture.md) · [Proposals](docs/adr/README.md) · [Acceptance](docs/testing.md)

Method names locate the candidate implementation. Sources for v1.0, CONTRACT v0.2 and earlier approvals are unverified. No line-by-line compatibility claim can be made. New formats, file tiers and reconstruction proposals need an owner decision.
