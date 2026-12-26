# Foundation change record

[简体中文](changes.zh-CN.md)

Base `7709e97` contained the project description and Apache-2.0 license. The license and the original description are retained. No existing motion code, project format or historical ADR was found. [Source differences](history/README.md) identify what is still missing.

| Area | Delivered change | Recheck |
|---|---|---|
| BE-001 · `a22770c` | Five Cargo packages, immutable vectors, local CLI, AppContainer process, SQLite log, interrupted host recovery and Python verifier. | M0, M1, M2 |
| G1 · `f2e21d4` | Locked acceptance controller, fault and mutation scenarios, complete coverage inventory, substitute adapter, named random streams and read-only custody checks. | T01–T10 |
| Handoff · `74cd830` | Parallel English and Simplified Chinese documentation, owner review proposals, reusable CLI examples and a seven-file public sample. | M3 |
| Transfer verification | [Report reader](evidence.md) cross-checks the full source inventory, locked build, primary dispatches, restart observations and fresh project. | M3.report-reader |

## Changes prompted by failures

- A required temporary profile and minimal environment fixed real process startup. The nested launch limitation remains documented.
- Persisting effective session limits lets a second implementation distinguish legitimate and false denials.
- The test provider now flushes its deliberately oversized header so the frame limit is exercised.
- Interrupted parents now retain the final shared consumption. Lookup rechecks the current read scope. The verifier detects a relabeled denial even after hashes and exports have been rebuilt.
- A sender could omit a source from the report index or change both sides of a reported comparison together. The reader now enumerates the trusted inputs and checks the measurements against independent files. The 15 transfer examples include a genuine report and 14 negative cases.

See [progress](progress/BE-001.md) for run IDs and outcomes. The latest report's source digest controls the comparison. Development checkpoints are historical experiments. Older preliminary experimental bundles may lack the later mandatory session fields. Keep the corresponding reader and original bytes with those reports.

## Rollback boundary

Retain the source commit, lock, reader, exported data and independently held checkpoint together in a review record, with distinct custody for the checkpoint. To compare revisions, build a separate checkout and use a separate project. Do not reuse grants across artifacts, downgrade isolation or reinitialize a damaged database. No project migration or remote publication is part of this candidate.
