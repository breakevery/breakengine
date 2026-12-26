# Security model and evidence limits

[简体中文](security-model.zh-CN.md)

The local demo trusts the test administrator, CLI binary, Windows kernel, SQLite library, host storage and controller. Treat the manifest, business messages and plug-in process as untrusted. The verifier must be obtained independently of an untrusted bundle.

## Boundaries exercised on Windows x64

| Boundary | Control | Evidence and limit |
|---|---|---|
| Deployment | One built-in sample manifest, temporary `be-test-*` project, new plan tied to the actual SHA-256 of the executable. | T01 and T07. Fixed deployment-owner selection is a test convenience. Anyone controlling the same trusted desktop can exercise this fixture. |
| Authorization | Intersect declared permissions, exact human test grant, deployment allowlist, session ceiling and parent resource. Read current durable authority before dispatch and commit. | T03, T07 and T09. A separate process revokes the grant across a barrier. No production identity provider or signed distribution. |
| Process | Create a fresh AppContainer profile with zero capabilities, specify two child pipe ends, start suspended and validate the token SID, capability count and job membership before resume. | T08 and architecture/isolation.json. No fallback to a less restricted carrier. See Microsoft's [AppContainer overview](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation) and [launch attributes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute). |
| Files | Stage a digested executable in its own directory. Grant the container read/execute there and hold a read handle denying write/delete sharing. The child receives no project path or journal handle. | The independent probe saw Win32 access denied (5) on a private synthetic file for read and write, and on creating a local file. Other ACLs, shared resources and AppContainer-accessible OS resources remain outside this proof. |
| Network | Request no networking capability. No test uses an Internet service. External effects use a controlled in-memory target with withheld acknowledgment. | Token capabilities are checked. No packet capture, firewall change or universal egress guarantee. Online preparation and Git transport are outside the run. |
| Resources | One process per job, 128 MiB process memory, kill on final job-handle close, 16 KiB RPC maximum and a deadline for each exchange. | Native crash, oversized header and timeout tests check exits and cleanup. See [job limits](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-setinformationjobobject). No CPU, disk-quota or kernel-hardening certification. |
| Storage | Single business writer and independent revocation. SQLite immediate writes check the cursor, predecessor, protected version and grant. | T04 and T05. An attacker controlling both the data and all references could replace a coherent chain. No off-device witness. |

## Operational assumptions

The deployment uses an exclusive lease on a local NTFS directory. Do not put the working database on a sync share or use it for multiple machines. The active user account, parent folders and audit files must stay under trusted control. Same-user tampering is detectable in the covered scenarios but cannot be universally prevented by this fixture. The primary execution path does not load test providers or fault switches.

The process adapter builds a minimal environment, with OS paths and temporary paths redirected to staging. Normal cleanup owns only the staging files and temporary profile it created. A hard termination can bypass cleanup, so keep interrupted work under the disposable root. See the [profile API](https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-createappcontainerprofile) and [implementation](../hosts/cli/src/sandbox.rs).

## Data handling

Use synthetic keys and targets only. Structured inputs may be recorded in full. Redaction covers unknown structures and known test sentinels. A syntactically valid field can still carry sensitive data. Pattern scanning is a review aid. Keep evidence, checkpoints, original review material, tool caches and debug logs out of public commits. The [minimal example](../samples/be-001/README.md) includes no trusted anchor. See [security reporting](../SECURITY.md).
