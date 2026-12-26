# 恢复手册与 BE-001 报告

[English](recovery.md)

执行 `.\tools\foundation.cmd recovery --offline --jobs 2`。控制器创建独立临时项目并为每个子进程持有进程句柄。先记录实际分发与暂存返回，通过另一只读连接核对 SQLite 末端，再在宿主等待屏障应答时终止宿主。中断时机由握手确定。

## 阅读主样本证据

| 位于 `evidence/<run-id>/recovery/` | 观察结果 |
|---|---|
| `grant.json`、`requests.jsonl`、`invocation.json` | 具体计划和测试授权、三个输入及前两次回执。 |
| `dispatches.json` | R1、R2、R3 业务分发依次为 1、0、1。握手流量不计入。 |
| `interruption-observer.json` | R3 在暂存屏障前已返回补丁。最后确认位置为意图 23。宿主退出码 1，子进程句柄指示终止。 |
| `pending-bundle/`、`before-restart/` | q22 未决，R3 尚无回执和事件。状态保持版本 8。 |
| `restart-1.json` 和 `restart-2.json` | 第 24 条为 q22 的 ABORT_LOCAL，第 25 条为 SESSION_ABORT。没有重新分发。第二个恢复进程没有新增工作，末端不变。 |
| `recovery.json`、`bundle/` | 最终 READY、版本 8、speed 2，当前速度、位置和累计命中均为零。一个事件、一次交付，无未决和待核对请求。 |

序号来自固定样本。实现不会为凑序号填充记录。测试观察者在 `checkpoints/<run-id>/` 中另外保留 `recovery-before.json` 和 `recovery.json`，后者与原始运行第 1 至 25 条匹配。参照在本机独立保存，仍受同机信任边界限制。

## 处置矩阵

| 最后已确认事实 | 操作 | 证据 |
|---|---|---|
| 审计关闭或 OPEN 写入失败 | 禁止受理，未观察区间标为未知。不得启动业务实例。 | T04.disabled、T04.sqlite-open |
| ACCEPT 插入回滚 | 未持久受理，分发为零。保留数据库和错误诊断。 | T05.accept |
| 只有 ACCEPT | 关联原请求追加 ABORT_BEFORE_INTENT，不调用处理器。 | T05.intent、T05.accepted |
| 本地意图、提交失败或仅有暂存结果 | 确认提供者仅有受管本地效果，追加 ABORT_LOCAL，保留旧状态。 | T05.local-copy、T05.commit |
| 外部效果不明 | 保留操作标识，记为 PENDING_REVIEW，阻止盲目重试。须人工从目标侧另行核对。 | T05.external、T05.external-retry |
| 已落盘但丢失确认或回执 | 从实际提交重建。有权重试时引用原结果，新增分发为零。 | T05.confirmation、T09.disconnect |
| 损坏、不完整、缺失或冲突 | 停止写入，保留原始副本和具体断点，核对独立参照。禁止截断或伪造 INIT。 | T05.chain-*、T06 |
| 实时撤销或进程故障 | 受管写入前重新核对权限。移除失败注册，必需项失败时阻止会话继续。 | T07、T08 |

## 从现场副本再恢复一次

使用一次成功的主样本和 `demo` 或 `recovery` 生成的常规构件。确认源目录与独立检查点属于同一次运行。以下命令只操作合成项目的新副本。出现非预期错误时停止。

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/before-restart/audit.sqlite" } | Sort-Object Name -Descending | Select-Object -First 1).Name
$bin = if ($env:CARGO_TARGET_DIR) { Join-Path $env:CARGO_TARGET_DIR debug } else { "target\debug" }
$hostExe = Join-Path $bin breakengine.exe
$copy = Join-Path ([IO.Path]::GetTempPath()) ("be-test-copy-" + [guid]::NewGuid().ToString("N"))
Copy-Item -LiteralPath "evidence/$run/recovery/before-restart" -Destination $copy -Recurse
$opts = @("--project", $copy, "--checkpoint", "checkpoints/$run/recovery-before.json")
& $hostExe status @opts
& $hostExe recover @opts
& $hostExe recover @opts
& $hostExe export @opts --out (Join-Path $copy bundle)
.\tools\verify.cmd --bundle (Join-Path $copy bundle) --checkpoint "checkpoints/$run/recovery-before.json"
```

重新恢复的记录拥有新的时间戳。比较实际状态和阶段。本次分支上，原来的恢复前检查点仅覆盖第 1 至 23 条，后续末尾应保持未知。第一次恢复分支的末端检查点无法为新后缀作证。

SQLite 故障包括真实的 AFTER INSERT 回滚触发器以及实际事务成功后扣留确认的测试适配器。外部目标使用内存模拟。触发器和宿主终止均未实测硬件掉电，也不能证明远程服务的行为。见[威胁模型](security-model.zh-CN.md)和[审计提案](adr/0006.zh-CN.md)。
