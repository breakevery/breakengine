# Architecture decision register

[简体中文](README.zh-CN.md)

The numbering and subjects follow appendix A.4 of the brief. **All twelve are proposals. Approver and approval date are intentionally blank.** An experiment provides implementation evidence only. Adoption requires source reconciliation, evidence review and a separate owner record.

| ID and subject | Status | Review before acceptance |
|---|---|---|
| [0001 · Kernel and domain boundary](0001.md) | Experiment available | Offline kernel and verification with graphics and AI absent |
| [0002 · Rust and dependency policy](0002.md) | Experiment available | Rebuild, lock and license inventory |
| [0003 · Isolation and carrier order](0003.md) | Experiment available | Process failures and comparison with in-process and Wasm carriers |
| [0004 · Commands and idempotency](0004.md) | Experiment available | Retry, delegation and uncertainty transitions |
| [0005 · Capabilities and approval](0005.md) | Experiment available | Scope, lifetime, revocation and delegation tests |
| [0006 · Audit protocol and recovery](0006.md) | Experiment available | Fixed bytes, independent reader and fault recovery |
| [0007 · Simulation and state format](0007.md) | Evidence pending | Named streams, input order and first divergence |
| [0008 · Interfaces and language bindings](0008.md) | Evidence pending | Negotiation, ownership and compatibility cases |
| [0009 · Launcher and initial trust](0009.md) | Experiment available | Offline preflight, consent, conflicts and degradation |
| [0010 · AI and privacy](0010.md) | Evidence pending | Model correction loop, budget stop and data handling |
| [0011 · Events and concurrency](0011.md) | Experiment available | Recovery, queue bounds, reentrancy and ordering |
| [0012 · Release and migration](0012.md) | Evidence pending | Historical projects, copy upgrade, rollback and older chain readers |

Review 0001, 0003, 0005, 0006 and 0009 first, then inspect supporting evidence for 0002, 0004 and 0011. Keep the later evidence gates in 0007, 0008, 0010 and 0012. Retain historical IDs. Use Withdrawn or Superseded by NNNN if an owner records such a decision. See the [owner checklist](../review.md).
