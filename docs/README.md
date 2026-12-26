# BreakEngine engineering library

[简体中文](README.zh-CN.md)

Use the [quick start](../README.md) for your first run. To investigate a failure, open that run’s summary.md and find its case in the [acceptance matrix](testing.md). Owners can start with the [review checklist](review.md). Each English document has a Simplified Chinese edition.

## Start here

- [BreakEngine · 肇枢](../README.md)
- [Building and operating the local test host](development.md)
- [Architecture and ownership](architecture.md)
- [CLI, process messages and receipts](protocol.md)
- [The ball configuration plug-in](../plugins/ball/README.md)

## Reproduce and verify

- [Acceptance matrix and evidence index](testing.md)
- [Transfer and verify a complete run](evidence.md)
- [Fixed acceptance inputs and counterexamples](progress/test-plan.md)
- [Recovery runbook and BE-001 report](recovery.md)
- [Verify a bundle offline](../tools/verify/README.md)
- [Read-only BE-001 example](../samples/be-001/README.md)
- [Security model and evidence limits](security-model.md)
- [Dependency and license review](dependencies.md)

## Maintenance and review

- [BreakEngine foundation implementation map](../BREAKENGINE_CONTRACT.md)
- [BreakEngine engineering rules](../AGENTS.md)
- [Contributing to BreakEngine](../CONTRIBUTING.md)
- [Security reporting](../SECURITY.md)
- [Sources and differences](history/README.md)
- [BreakEngine foundation handoff](progress/BE-001.md)
- [Foundation change record](changes.md)
- [Owner review checklist](review.md)
- [Architecture decision register](adr/README.md)

## Twelve proposed architecture decisions

- [0001 · Kernel and domain boundary](adr/0001.md)
- [0002 · Rust and dependency policy](adr/0002.md)
- [0003 · Isolation and carrier order](adr/0003.md)
- [0004 · Commands and idempotency](adr/0004.md)
- [0005 · Capabilities and approval](adr/0005.md)
- [0006 · Audit protocol and recovery](adr/0006.md)
- [0007 · Simulation and state format](adr/0007.md)
- [0008 · Interfaces and language bindings](adr/0008.md)
- [0009 · Launcher and initial trust](adr/0009.md)
- [0010 · AI and privacy](adr/0010.md)
- [0011 · Events and concurrency](adr/0011.md)
- [0012 · Release and migration](adr/0012.md)

## Reference files

[Case inventory](../tests/requirements.json) · [Dependency inventory](dependencies.json) · [Fixed inputs](../tests/fixtures/requests.jsonl) · [Original license](../LICENSE)
