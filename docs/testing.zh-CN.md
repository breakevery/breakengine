# 验收矩阵与证据索引

[English](testing.md)

[预先固定的清单](progress/test-plan.zh-CN.md)与[机器可读用例表](../tests/requirements.json)是复跑起点。每项用例在 `results.json` 中有独立名称、期望、实际、命令索引、退出码和相对路径。负例必须精确匹配诊断。只有完整执行 `check` 才统计 M3。

| 阶段 | 工程检查数 | 核对方式 |
|---|---:|---|
| M0 | 8 | 格式、实际依赖图、来源与许可、干净构建、Clippy、工作区测试发现、K10 反例和固定字节。 |
| M1 | 2 | 演示结果以及开发前固定的五项黑盒回归。 |
| M2 | 3 | 三请求主链、两次恢复、空白中文及空格目录的另一构建。 |
| G1 | 111 | 以下十组。案例前缀与下列短名以点拼接，如 `T03.child-scope`。 |
| M3 | 5 | 公开样本、独立报告核验、双语文档与 CI 约束、敏感模式扫描、无缺项的证据索引。 |

[控制器](../tools/foundation.py)串行调度[契约测试](../tools/g1.py)及[存储故障](../tools/faults.py)。[工作区检查](../tools/quality.py)验证 Rust 测试名称、通过和忽略数，Cargo 测试不反向调用控制器。129 项统计包含聚合检查，内部的 Rust 和黑盒测试不重复计分。用例清单的变更须独立审查。

<a id="t01"></a>

### T01 · 激活与冲突 (6)

真实实例停在 ACCEPT 屏障，另启进程预检五个无效计划。核对冲突路径、候选未启动、日志和原注册表不变以及关闭后注册表为空。

`valid` · `duplicate` · `cycle` · `schema` · `isolation` · `incompatible`

<a id="t02"></a>

### T02 · 输入与输出模式 (4)

按请求号核对回执和阶段。非法参数分发为零，错误补丁送达但不改状态。另查重复键、行长度、推导字段和脱敏。

`success` · `input` · `output` · `transport`

<a id="t03"></a>

### T03 · 范围与委派预算 (14)

逐层移除授权。跟踪子调用和事件续发的共同根请求。若子请求先提交，父请求再提交时必须发现版本已变化。

`no-approval` · `declaration` · `approval` · `policy` · `ceiling` · `target` · `bytes` · `time` · `child-scope` · `depth` · `calls` · `child-commit` · `event-budget` · `event-scope`

<a id="t04"></a>

### T04 · 强制审计 (6)

初始化前拒绝关闭审计。分别使用实验适配器和真实 SQLite 事务中止测试 OPEN 失败，区分成功、拒绝和处理器失败。

`disabled` · `unavailable` · `success` · `denial` · `handler-failure` · `sqlite-open`

<a id="t05"></a>

### T05 · 持久化与重启 (18)

每个故障使用独立数据库。检查事务回滚、确认丢失、外部效果未知、并发写入、损坏及子提交前后中断。保留原件和两次恢复结果。

`accept` · `intent` · `commit` · `accepted` · `intent-only` · `local-copy` · `external-retry` · `external` · `confirmation` · `chain-damaged` · `chain-torn` · `chain-tail` · `chain-checkpoint` · `chain-gap` · `chain-authority` · `writer-busy` · `nested-staged` · `nested-committed`

<a id="t06"></a>

### T06 · 独立重放 (27)

只给独立读取器和写入被拒绝的副本。每个变更包须匹配诊断、首错位置及退出码。语义错误即使重新计算整链也要失败。分别判断内部一致与末端覆盖。

`d1` · `exp1` · `independent` · `changed` · `gap` · `order` · `semantic` · `business` · `unknown` · `torn` · `truncated` · `unanchored-prefix` · `prefix-coverage` · `state` · `receipt` · `event` · `missing` · `previous` · `budget` · `false-denial` · `forged-status` · `grant` · `type` · `checkpoint-inside` · `wrong-checkpoint` · `metadata` · `duplicate-key`

<a id="t07"></a>

### T07 · 授权与运行中变更 (16)

测试自批和伪造返回。改变计划、映像、期限或授权代次，分别在意图后及暂存后暂停。收紧策略及撤销后按请求号查询。同一计划摘要应显示不同授权状态。

`self-example.ball` · `self-ai` · `plugin-wire` · `target` · `plan` · `image` · `before-dispatch-next` · `before-dispatch` · `in-flight-next` · `in-flight` · `in-flight-plan` · `in-flight-image` · `expiry` · `plan-lifecycle` · `read-live` · `read-revoked`

<a id="t08"></a>

### T08 · 进程失败 (7)

记录具体实例、进程号、握手、原因、实际退出和残余注册。可选项失败按计划降级，必需项失败阻止后续业务。

`optional` · `required` · `timeout` · `oversize` · `wire` · `active-crash` · `active-timeout`

<a id="t09"></a>

### T09 · 重试与通知 (10)

分别在重启和后续提交后重试。持有进程句柄模拟回执丢失。核对原版本与引用、冲突判断、事件编号和重新授权后的补投。

`same` · `different` · `stale` · `recheck-scope` · `recheck-read` · `advanced` · `disconnect` · `redelivery` · `delivery-recheck` · `outbox`

<a id="t10"></a>

### T10 · 宿主替换 (3)

相同已批准前缀、构件和 R1/R2 输入分别运行 SQLite 宿主和独立内存日志宿主。复核两份导出、比较规范化记录及回执，替换宿主不得推进 SQLite 末端。见 architecture/dual-host.json。

`real` · `replacement` · `order`

## 后续追踪

下面根据 R2 第 18 章登记未验收范围。正式条文、数值门槛和平台条件仍待核实。以下十项不计入 G1。

<a id="t11"></a>

### T11 · 快照确定性

从快照重启三次各跑 1,000 步，改变一条输入后定位首次差异。

<a id="t12"></a>

### T12 · 事件压力

验证积压、丢失恢复、订阅撤销和递归事件预算。

<a id="t13"></a>

### T13 · 模型纠错闭环

真实模型两次可核对试跑，包含纠错结果和预算中止。

<a id="t14"></a>

### T14 · AI 权限

核对外发、生成插件的批准以及敏感资料导出。

<a id="t15"></a>

### T15 · 外部契约工具

对外部样例工程查出漏报的能力并给出可定位的诊断。

<a id="t16"></a>

### T16 · 预览替换

比较预览与无窗口结果，验证不兼容替换可回退。

<a id="t17"></a>

### T17 · CLI 与 GUI 一致性

同一身份跨前端核对结论、状态和可导出的审计引用。

<a id="t18"></a>

### T18 · 预检选择

不支持的模式、离线冲突及新增写权限应要求明确选择。

<a id="t19"></a>

### T19 · 离线创作

无账户、无模型时完成打开、编辑、保存、验证和导出全流程。

<a id="t20"></a>

### T20 · 领域重放

分别验收用户操作和越界样例，核对第 120、242 步命中、第 122 步重置和速度为 7 时第 35 步从候选 245 限制到 240。
