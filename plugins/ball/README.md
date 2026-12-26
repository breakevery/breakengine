# The ball configuration plug-in

[简体中文](README.zh-CN.md)

[Manifest](manifest.json) · [Implementation](src/main.rs) · [Wire protocol](../../docs/protocol.md)

`example.ball` is a real executable. It has no access to the Journal or the registry. The manifest requests `state.write:scene/draft/ball`. The operator must explicitly approve the plan and image in a temporary project before the host can launch it.

The sole command, `scene.ball.set@1`, accepts a target and an integer speed from 1 through 1,000,000. It requires READY, zero velocity, zero position, zero cumulative hits and the five-field configuration. The returned patch contains only speed. The host repeats schema and authority checks before committing. A release target is denied before the process handles the request.

| Field | Meaning in the exercise |
|---|---|
| speed | Configured value, initially 1, updated to 2 by R1 |
| v, x | Current velocity and position remain zero |
| phase | Remains READY |
| total_hits | Stored cumulative count, unchanged |
| hit_flag | Derived from phase being HIT, excluded from persistent fields |
| hit_delta | Per-step observation, excluded from persistent fields |

Run `cargo test --locked --offline -p ball` for bounded allocation and patch tests. Use `.\tools\foundation.cmd demo --offline --jobs 2` at repository root for the real isolated process. The original repository had no motion engine. There is no serve, physics or rendering loop here. [T20](../../docs/testing.md#t20) remains pending.
