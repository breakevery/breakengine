# Contributing to BreakEngine

[简体中文](CONTRIBUTING.zh-CN.md)

Read the [engineering rules](AGENTS.md), [candidate contract](BREAKENGINE_CONTRACT.md) and [development guide](docs/development.md). Work on a topic branch and start with `git status -sb`. Keep unrelated edits and historical inputs intact.

1. Name the affected invariant and test ID in the change description. For a defect, capture the smallest synthetic failure and its expected result before changing behavior.
2. Keep dependency direction toward [host-api](crates/host-api/src/lib.rs). Place test faults under [contract-tests](tools/contract-tests/) or the Python harness. Production must have a working path without them.
3. Pin every dependency change and include the source, license, build script and transitive differences. Review changes to [dependencies.json](docs/dependencies.json) independently of the tool that generated them.
4. Preserve the historical fixtures byte for byte. Propose a new version and an [ADR](docs/adr/README.md) for a protocol change. Include migration, failure cases and rollback. Leave the decision to the responsible owner.
5. Write the primary Markdown in English, add a `.zh-CN.md` peer with equivalent commands and limits, and link both from the [documentation index](docs/README.md). Update the [handoff log](docs/progress/BE-001.md).
6. Run `.\tools\foundation.cmd check --offline --jobs 2` on native Windows. Keep the run ID, source digest and individual failing case IDs. Include only a reviewed, minimal reproducer in a public change.

For review, describe what changed, where a failure would be visible and how to reverse the change without discarding user data. State any untested platforms and pending decisions. Do not turn off controls or suppress an expected failure. Follow [security reporting](SECURITY.md) for sensitive issues.
