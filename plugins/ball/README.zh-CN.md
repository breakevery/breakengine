# 球配置插件

[English](README.md)

[清单](manifest.json) · [实现](src/main.rs) · [进程协议](../../docs/protocol.zh-CN.md)

`example.ball` 是真实可执行程序。它无法取得 Journal 或注册表。清单申请 `state.write:scene/draft/ball`，宿主启动前须由操作者在临时项目中明确批准计划与构件。

唯一命令 `scene.ball.set@1` 接受目标和 1 至 1,000,000 的整数速度，要求状态为 READY、速度和位置为零、累计命中为零、配置恰有五个字段。返回补丁只有 speed。提交前宿主再次核对模式与授权。指向正式区时，宿主在插件处理业务前就会拒绝。

| 字段 | 本例语义 |
|---|---|
| speed | 配置值，初始 1，R1 将它改为 2 |
| v、x | 当前速度和位置保持零 |
| phase | 保持 READY |
| total_hits | 持久化累计量，保持不变 |
| hit_flag | 由 phase 是否为 HIT 推导，不进入持久字段 |
| hit_delta | 单步观察量，不进入持久字段 |

执行 `cargo test --locked --offline -p ball` 检查分配上限及补丁。仓库根目录运行 `.\tools\foundation.cmd demo --offline --jobs 2` 启动真实隔离进程。初始仓库没有运动实现，此处未实现发球、物理或渲染循环。[T20](../../docs/testing.zh-CN.md#t20) 仍待验收。
