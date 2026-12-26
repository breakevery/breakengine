# 搬运并复核完整运行

[English](evidence.md)

完整检查会产生两个私有目录，分别保管 `evidence/<run-id>` 和 `checkpoints/<run-id>`。前者包含原始数据库和故意破坏的副本，后者保存各用例参照。源码仓库只收录审核过的[合成样本](../samples/be-001/README.zh-CN.md)。

## 验收交接材料

1. 解压前将归档摘要与可信记录比对。随文件一起提供的摘要能发现传输差错，无法证明材料出自谁。
2. 将源码包解压至空目录并进入 `breakengine` 文件夹。在这里解压证据包，确认路径为 `evidence/<run-id>/results.json`。保留原有名称和换行，不合并不同运行。
3. 仅当参照来自独立可信途径时，将其置于包外的 `checkpoints/<run-id>`。有多次运行时明确选择目标，示例默认选择最近一次生成完整索引的运行。

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/workspace/inventory.json" } | Sort-Object Name -Descending | Select-Object -First 1).Name
py -3 -I -B tools/verify/report.py --run "evidence/$run" --sources .
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle"
```

使用 Python 3.11 或更新版本。本地已准备好的工作区可将 `py -3` 换成 `.\.local\python\Scripts\python.exe`。两个读取器都不要求 Cargo 或宿主运行。重定向输出时保存在证据目录和验证包之外。

## 分别回答两个问题

[report.py](../tools/verify/report.py) 核对文件集合、SHA-256、路径、退出码、逐项证据、分组统计及第二次构建。它将两份锁文件和读取器的摘要与源码索引比对，检查离线 Cargo 命令，并对照最后一项检查前保存的清单核对用例和命令记录。对于主演示和恢复样本，它从宿主观察记录重新统计分发次数，核对回执、阶段、中断请求、两次重启报告及最终快照。

指定 `--sources` 后，读取器会独立枚举可信源码树的完整输入集合，逐一比对文件字节摘要及应测清单。请使用未修改的检出目录或源码包。源码目录中多出或漏列输入都会失败。本机工具、构建产物、运行证据及历史原件附件不在比对范围内。省略选项时，源码清单仅为自报。报告一致退出 0，核对失败退出 1，用法错误退出 2。读取器不会执行记录中的命令，也无法证明材料作者身份及独立检查点的覆盖范围。

| 诊断 | 优先核查 |
|---|---|
| `SOURCE_SET`、`SOURCE_DIGEST`、`SOURCE_BINDING` | 对应提交、输入清单、文件字节、Cargo 和 Rust 工具链锁、验证器摘要。 |
| `RUN_PARAMETERS`、`BUILD_LEDGER`、`COMMAND_EXIT` | 环境参数、命令顺序及实际退出码。 |
| `DISPATCH_OBSERVATION`、`BUSINESS_RESULT` | 宿主消息、请求号和各请求终态回执。 |
| `INTERRUPTION_PROOF`、`RECOVERY_PROOF`、`FRESH_RESULT` | 控制器观察、中断时未决状态、两次重启及另一个项目的结果。 |

[main.py](../tools/verify/main.py) 核对审计语义并独立重算业务。主样本应为版本 8、speed 2、v 0 且无未决请求。只有独立保存且匹配的链尾参照才能确认覆盖至第 25 条。参阅[验证器手册](../tools/verify/README.zh-CN.md)。传输完全正确的故障样本在语义检查时仍应失败。

## 可选的离线依赖缓存

本地交接可另附 `BreakEngine-offline-registry-*.zip`，仅含锁定的依赖归档和对应注册表索引。作为私有构建缓存保管。缓存不含 Rust 工具链、Windows SDK、编译器、凭据和用户 Cargo 配置。将它解压至源码外的新目录。固定工具已在 PATH 时，将当前会话的 `CARGO_HOME` 设为解压后的 `cargo-cache` 子目录。按[开发指南](development.zh-CN.md)先执行 `doctor` 再执行 `check`。如果项目内存在私有的 `.local/rustup`，控制器优先使用配套的本地缓存。

检查失败时保留两个目录。先看第一条实际退出码与预期不符的命令，再对照用例诊断与权威末端。禁止用从可疑包读取的值替换不匹配的检查点。
