# BE-001 只读样例

[English](README.md)

[验证包](bundle/)来自一次性项目，含真实导出的 25 条记录和合成输入。包内无可执行文件、原始数据库、个人路径或可信检查点。复制这些文件和[验证脚本](../../tools/verify/main.py)即可复算内部一致性。

在仓库根目录运行 `.\tools\verify.cmd --bundle samples/be-001/bundle`。预期退出 0，`internal=consistent`、`business_replay=recomputed`、未决请求为零、`tail_coverage=unknown`。这是历史样本，不能沿用其中的批准，也不能要求另一次构建与样本构件摘要相同。

| 请求 | 受理 | 意图 | 终态 |
|---|---:|---:|---|
| q8 | 8 | 9 | 10 COMMIT，speed 2 |
| q11 | 11 | 无 | 12 DENY，SCOPE_DENIED |
| q22 | 22 | 23 | 24 ABORT，ABORT_LOCAL |

第 25 条结束中断会话。[状态](bundle/state.json)、[回执](bundle/receipts.jsonl)与[事件](bundle/events.jsonl)分别对照[链记录](bundle/chain.jsonl)。[初始状态](bundle/initial.json)、[清单](bundle/manifest.json)与[锁](bundle/lock.json)绑定部署。单凭验证包无法证明实际分发次数。需要独立进程观察时，请复跑[恢复](../../docs/recovery.zh-CN.md)并查看控制器证据。
