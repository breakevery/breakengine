# Verify a bundle offline

[简体中文](README.zh-CN.md)

[main.py](main.py) is a standalone Python 3.11+ standard-library reader. It opens inputs read-only, never calls the host, never loads project code and has no repair mode. Run a trusted copy with isolated imports and bytecode writes disabled. Keep reports outside the input folder.

```powershell
py -3 -I -B tools/verify/main.py --vector tests/fixtures/audit_0001.bin
py -3 -I -B tools/verify/main.py --vector tests/fixtures/g1_0001.bin
py -3 -I -B tools/verify/main.py --bundle samples/be-001/bundle
```

For a fresh export copy the reader to a clean directory as `main.py` and put the seven attachments under `bundle/`. Transfer the trusted controller's checkpoint independently as `outside.json`. If unavailable, omit the option and retain the unknown coverage in the report.

```powershell
py -3 -I -B main.py --bundle bundle --checkpoint outside.json
py -3 -I -B main.py --bundle bundle
```

## How to read the single JSON result

| Field | Interpretation |
|---|---|
| internal, checks | Performed checks include byte canonicalization, sequence, previous link, content, phase transitions, grant binding, state and matching exports. An unreached or inapplicable check remains unknown. |
| records_checked, first_error | Number of validated rows and the first diagnostic, with a 1-based record number or attachment name. |
| business_replay | Recomputed from committed inputs. Redacted denials limit the claim to visible commits. |
| checkpoint_coverage | A matching reference attests to the prefix through its own sequence. A reference beyond the supplied data reveals truncation. |
| tail_coverage | Matches only when the supplied independent reference ends exactly at this tip. Without it, a coherent shorter prefix has an unknown tail. |
| unresolved, unclosed_session, missing_attachments | Check each before operating. Internal consistency alone allows legitimate pending work. |
| external_effects | Always unknown to this reader. It has no external witness. |
| input_files_unchanged | Before and after SHA-256 checks agree. The acceptance harness also denies writes and creation on its disposable reader copy. |

Exit 0 denotes a consistent input, 1 invalid or inconsistent data, 2 a missing attachment or usage error. Argument parsing errors use standard error. Unsupported versions, duplicate keys, broken links, illegal transitions, incompatible manifests, untrusted checkpoints inside the bundle and changed exports are failures. Do not overwrite the reference on mismatch.

Inputs are bounded to 64 MiB per attachment and 128 KiB per chain row. This implementation covers a single segment, the experimental scalar deployment and the two fixed vectors. Memory use grows with input. Keep untrusted data separate from trusted scripts. See [ADR 0006](../../docs/adr/0006.md), [the sample](../../samples/be-001/README.md) and [T06](../../docs/testing.md#t06).
