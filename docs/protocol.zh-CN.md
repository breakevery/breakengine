# CLI、进程消息与回执

[English](protocol.md)

这些协议仍属试验。[ADR 0004](adr/0004.zh-CN.md)说明身份与重试，[0006](adr/0006.zh-CN.md)说明审计字节，[0008](adr/0008.zh-CN.md)说明兼容性。完整 PowerShell 会话见[开发指南](development.zh-CN.md)。

## 管理命令

原生入口为 `breakengine.exe <action> --project <临时目录>`。在当前进程 TEMP 根下使用新的 `be-test-*` 目录。选项由键值成对组成。默认使用项目内清单和宿主旁的 `ball.exe`。可用 `--manifest` 和 `--plugin` 指定预检和测试输入。传入的检查点必须匹配项目、段号、序号和摘要。

| 操作 | 行为 |
|---|---|
| `init-test` | 创建目录、日志、起点记录、清单副本、锁和写入租约。拒绝已有目录。 |
| `plan` | 返回解析顺序、计划与映像摘要、差异、授权状态和请求的隔离方式。预检不执行插件。 |
| `approve-test --as deployment-owner --plan <摘要>` | 仅在一次性项目批准当前精确计划。`--ttl-ms` 为 1 至 3,600,000 毫秒，默认一小时。 |
| `revoke-test --as deployment-owner` | 禁用授权并推进代次，可在业务会话中执行。 |
| `run` | 开启会话，读取受限 JSON Lines，返回回执，输入结束时投递通知并关闭。 |
| `status` | 管理快照。`--request <编号>` 查询单项终态回执，核对当前读取权限。 |
| `export --out <新目录>` | 写出七个独立验证输入。拒绝覆盖已有目录。 |
| `recover --checkpoint <外部文件>` | 在新进程中处理未完成请求。检查点可省略，详见[恢复指南](recovery.zh-CN.md)。 |
| `doctor` 和 `vector-d1` | 无需项目，分别探测平台和逐字节输出历史向量。 |

拒绝关闭 `--audit`。测试用的 `--barrier` 可选 accepted、intent、staged 和 committed，等待控制器另起一行发送 `go` 或终止宿主。`--delivery manual` 保留待发通知，`--delivery redeliver` 额外要求重投。`--follow <事件编号>` 仅在已交付事件、有效订阅和原始因果上下文下发起子调用。故障注入与替换存储只在 `be-lab.exe` 中可选。

## 业务输入

```json
{"command":"scene.ball.set@1","key":"draft-ball-008","expected_version":7,"args":{"target":"scene/draft/ball","speed":2}}
```

每行一个 UTF-8 JSON 值，含行结束符最多 8,192 字节，每个会话最多 64 个值。宿主拒绝重复键、浮点值和错误语法。这些错误以及非对象值产生 TRANSPORT 记录。能形成对象的请求由宿主分配编号，ACCEPT 持久化后才校验模式。未知或敏感结构只保留摘要和脱敏标记。禁止输入真实秘密。

严格限定四个字段。键由 1 至 96 个 ASCII 字母、数字、点、下划线或短横线组成。期望版本为非负的有符号 64 位整数。资源路径以斜杠分隔，最长 192 字节，不得有空段、单点或双点段。样例仅授权 `scene/draft/ball`。速度为 1 至 1,000,000 的整数。输入不能指定身份或批准。

## 进程协议 wire 1

以下每行代表一帧正文。实际传输时，每段正文前加四字节小端无符号长度，范围为 1 至 16,384。协议无换行分隔。宿主严格比对回复中的协议版本、实例身份或请求引用及输出结构。

```jsonl
{"wire":1,"op":"activate","id":"example.ball","version":"0.1.0","commands":["scene.ball.set@1"]}
{"wire":1,"op":"ready","id":"example.ball","version":"0.1.0","commands":["scene.ball.set@1"]}
{"wire":1,"op":"invoke","request":"q8","command":"scene.ball.set@1","args":{"target":"scene/draft/ball","speed":2},"state":{"phase":"READY","speed":1,"v":0,"x":0,"total_hits":0}}
{"wire":1,"op":"stage","request":"q8","patch":{"speed":2}}
{"wire":1,"op":"stop"}
{"wire":1,"op":"stopped"}
```

激活上限 2,000 毫秒。调用时间取 2,000 毫秒和根请求剩余时间的较小值。关闭请求上限 1,000 毫秒。长度错误、管道关闭或超时会导致实例失败。返回补丁必须与输入投影一致，确认前仅在暂存区可见。实验提供者的子调用经过同一总线，沿用收窄后的上下文。

## 解释结果

CLI 输出 JSON Lines。通过 `kind` 区分进程生命周期、分发、返回、回执、通知、快照和错误。回执的 `audit_ref` 指向终态记录，`commit_ref` 指向原提交或为空。`version` 是当前版本，`result_version` 是返回结果对应的版本。见[三条实测回执](../samples/be-001/bundle/receipts.jsonl)。

| 结果 | 含义 |
|---|---|
| OK、REPLAYED | 持久提交一次，或通过新的受理与重放记录读回原结果。 |
| INVALID_INPUT、SCOPE_DENIED、KEY_CONFLICT、VERSION_CONFLICT | 对照回执阶段。拒绝没有意图，并发版本变化也可能在分发后导致失败。 |
| INVALID_OUTPUT、HANDLER_FAILED、AUTH_CHANGED | 无受管提交。核对意图及原因。 |
| ABORT_BEFORE_INTENT、ABORT_LOCAL、PENDING_REVIEW | 恢复已对中断分类。外部效果不明时禁止盲目重试。 |

原生程序退出 0 表示命令处理结束，回执中仍可能有业务拒绝。退出 2 表示用法错误，3 表示部署或策略错误，4 表示审计、连续性或恢复错误，5 表示传输中断。Windows 控制器主动终止宿主时观测到退出 1。[验证器退出码](../tools/verify/README.zh-CN.md)另有约定。
