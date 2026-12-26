# BreakEngine 地基实现映射

[English](BREAKENGINE_CONTRACT.md)

**候选草案，待负责人复核。** 固定引用为 BreakEngine-Charter-v1.1.md 第 04 章（不变量）和第 05 章（接口职责）。任务书附录 A 记录的来源 SHA-256 为 `d9965816354eb347c8f6c0649a5effbb3d703afefcdd061672dadbd45c964dfe`。完整原件待核验，见[来源登记](docs/history/README.zh-CN.md)。以下内容用于定位实现和差异，条款原文以固定来源为准。

## 实现与证据

证据路径均相对于一次完整运行的 `evidence/<run-id>/`。T11 及以后的链接表示待验证责任，未计入 G1。

| 编号 | 实现入口 | 代表性诊断 | 关联测试及证据 | 实现范围与缺口 |
|---|---|---|---|---|
| K01 | [runtime](crates/core/src/runtime.rs) · [store](hosts/cli/src/store.rs) | AUDIT_REQUIRED, AUDIT_UNAVAILABLE | [T04](docs/testing.zh-CN.md#t04) [T05](docs/testing.zh-CN.md#t05) · `T04/sqlite, T05/commit` | 各阶段以确认位置为准。失去确认后停止受理。未测物理掉电。 |
| K02 | [bus](crates/core/src/bus.rs) · [entry](hosts/cli/src/entry.rs) | INVALID_INPUT, INVALID_OUTPUT | [T02](docs/testing.zh-CN.md#t02) [T12](docs/testing.zh-CN.md#t12) · `T02/schema` | 受管补丁须通过 invoke。管理操作和事件续发有独立边界。尚无通用数据句柄。 |
| K03 | [bus](crates/core/src/bus.rs) · [adapter](hosts/cli/src/adapter.rs) | DECLARATION_DENIED, APPROVAL_DENIED, SCOPE_DENIED, SESSION_DENIED | [T03](docs/testing.zh-CN.md#t03) · `T03` | 对声明、负责人批准、部署策略、资源及调用上限逐项求交。当前仅有一个草稿资源。 |
| K04 | [audit](crates/core/src/audit.rs) · [codec](hosts/cli/src/codec.rs) | UNSUPPORTED_FORMAT, BODY_HASH | [T06](docs/testing.zh-CN.md#t06) · `workspace/vectors.json, verify` | d1 和 exp1 分开保存，验证遇未知格式失败。发布格式及迁移契约尚未确认。 |
| K05 | [runtime](crates/core/src/runtime.rs) · [store](hosts/cli/src/store.rs) | ROOT_REQUIRED, REVOKED, AUTH_CHANGED, READ_DENIED | [T07](docs/testing.zh-CN.md#t07) [T14](docs/testing.zh-CN.md#t14) · `T07` | 管理入口仅限测试负责人，实时核对代次及读取范围。固定身份限临时测试项目，生产认证待定。 |
| K06 | [plan](crates/core/src/plan.rs) · [sandbox](hosts/cli/src/sandbox.rs) | DUPLICATE_COMMAND, DEPENDENCY_CYCLE, PLUGIN_TIMEOUT | [T01](docs/testing.zh-CN.md#t01) [T08](docs/testing.zh-CN.md#t08) · `T01/registry, T08` | 全部必需实例激活后才发布注册表，失败实例及其依赖方退出注册。真实宿主仅接受固定样例计划。 |
| K07 | [mechanisms](crates/core/src/mechanisms.rs) · [codec](hosts/cli/src/codec.rs) | STREAM_LIMIT, STEP_LIMIT, INVALID_OUTPUT | [T11](docs/testing.zh-CN.md#t11) · `workspace/tests.json, recovery/bundle` | 内核掌管显式逻辑步、具名种子流、状态形状和投影。配置的 step 为 null。完整快照重放和分歧定位待测。 |
| K08 | [bus](crates/core/src/bus.rs) · [adapter](hosts/cli/src/adapter.rs) | CHILD_SCOPE_DENIED, CALL_LIMIT, DEPTH_LIMIT, RESOURCE_LIMIT, TIME_LIMIT | [T03](docs/testing.zh-CN.md#t03) [T12](docs/testing.zh-CN.md#t12) · `T03, T05/nested-staged` | 子调用、事件续发和恢复保留根请求、深度和剩余额度。完整递归事件调度待测。 |
| K09 | [history](crates/core/src/history.rs) · [entry](hosts/cli/src/entry.rs) | KEY_CONFLICT, VERSION_CONFLICT, SUBSCRIPTION_DENIED | [T09](docs/testing.zh-CN.md#t09) [T12](docs/testing.zh-CN.md#t12) · `T09, architecture/dual-host.json` | 提交后同步返回回执，另行轮询持久化通知。现支持单订阅者和显式重复处理，积压策略待定。 |
| K10 | [runtime](crates/core/src/runtime.rs) · [sandbox](hosts/cli/src/sandbox.rs) | K10 forbidden, ISOLATION_UNAVAILABLE | [T10](docs/testing.zh-CN.md#t10) · `architecture` | 核对包身份、扫描 Rust 语法并对照两个日志实现。替换宿主仍共用 Windows 进程载体。其他平台待测。 |

## 第 05 章的职责映射

| 接口 | 本轮候选调用边界 |
|---|---|
| IPlugin | `Plan::resolve` 只读预检，`Platform::start/stop` 建立或收回进程，`Runtime::open` 暂存并整体发布。 |
| ICommandBus | `Runtime::discover/invoke/lookup` 过滤可见命令、受理请求和按当前权限查询结果。业务返回值为 `Result<Value>`，其中回执含业务结论，外层错误表示通道或会话失败。 |
| IEventBus | `subscribe/unsubscribe/poll/continue_event` 使用单订阅者、持久事件位置和原始预算。 |
| IAuditSink | 内核内部 `write` 经 `Journal::persist(record, operation) -> Result<Position>` 等待确认，`History::checkpoint` 生成当前视图。可信观察者另外留存参照。 |
| IHostAdapter | [host-api](crates/host-api/src/lib.rs) 暴露 Codec、Platform 与 Journal。操作系统句柄、路径及构件读取仅在宿主端。 |
| IAIPlugin | G1 未接入运行时模型。测试中名为 ai 的主体仅验证无自批权限。 |

[消息与错误](docs/protocol.zh-CN.md) · [架构](docs/architecture.zh-CN.md) · [待决记录](docs/adr/README.zh-CN.md) · [验收依据](docs/testing.zh-CN.md)

方法名用于定位当前候选实现。v1.0、CONTRACT v0.2 和批准记录未核实，无法逐条声明兼容。新增格式、文件层级和重建建议均须由负责人决定。
