# BreakEngine · 肇枢

[English](README.md)

由 Breakevery 开发的通用图形引擎内核，一切皆插件。

**BE-001 和 G1 工程候选**包含本地命令总线、真实 Windows 插件进程、SQLite 日志和独立验证器。可以实测回执丢失后如何读回已提交结果，以及如何恢复未提交的操作。接口和 ADR 仍待负责人复核。

[文档集](docs/README.zh-CN.md) · [契约映射](BREAKENGINE_CONTRACT.zh-CN.md) · [进程边界](docs/security-model.zh-CN.md) · [复核清单](docs/review.zh-CN.md)

## 从空目录开始

使用原生 Windows x86-64、MSVC x64 C++ 工具、Windows SDK、NTFS、带 sqlite3 的 Python 3.11+ 和 Rust 1.88.0，目标为 `x86_64-pc-windows-msvc`。离线验收无需显卡、账户、图形界面、AI 服务或外部数据库。工作目录和 TEMP 请放在本地磁盘。阻止创建 AppContainer 的外层沙箱不能运行这套验收。

把源码包解压到空目录，在包含 `Cargo.toml` 的目录打开 PowerShell。联网克隆示例见[开发指南](docs/development.zh-CN.md)。**断网前**安装缺少的前置工具并准备依赖缓存。

```powershell
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

## 离线运行

```powershell
.\tools\foundation.cmd check --offline --jobs 2
```

启动器优先使用本项目 `.local\python` 虚拟环境，其次使用 Windows Python 启动器。标准 Python 安装也可直接执行 `py -3 tools/foundation.py check --offline --jobs 2`。内存紧张时改为 `--jobs 1`。无需修改执行策略。

首先打印 `Evidence: evidence/<run-id>`，然后逐项打印 PASS，最后一行显示总结果及文件数。打开该目录的 `summary.zh-CN.md` 或 `summary.md`。控制器核对固定用例清单、干净构建、两套编码实现、真实进程终止、空目录复跑、反例和文件摘要。漏测、忽略 Rust 测试、退出码异常或缺失证据均使命令失败。

| PowerShell 命令 | 用途 |
|---|---|
| `.\tools\foundation.cmd doctor --offline --jobs 2` | 检查工具、缓存归档、SDK、作业对象支持和构件路径。隔离效果仍需实测启动。 |
| `.\tools\foundation.cmd demo --offline --jobs 2` | 从未授权状态开始，显式批准合成测试计划，运行 R1 与 R2。 |
| `.\tools\foundation.cmd recovery --offline --jobs 2` | 运行三次请求，在指定屏障终止宿主，两次启动新进程恢复。 |
| `.\tools\foundation.cmd check --offline --jobs 2` | 运行 M0 至 M3，包含 [T01–T10](docs/testing.zh-CN.md) 及新源码副本的第二次构建。 |

## 核对业务结果

| 请求 | 业务分发 | 应观察的结果 |
|---|---:|---|
| R1 · 草稿速度 2 | 1 | 提交一次，生成一条待发通知，版本 8。 |
| R2 · 正式区 | 0 | SCOPE_DENIED，无意图记录。 |
| R3 · 草稿速度 3 | 1 | 插件已返回补丁，宿主在提交前终止。恢复仅追加一次 ABORT_LOCAL。 |

最终状态是 READY，`speed=2`、`v=0`、`x=0`、`total_hits=0`。配置速度不会发球。第二次恢复不新增记录。须人工核对的情况见[恢复手册](docs/recovery.zh-CN.md)。

## 不启动引擎进行独立验证

```powershell
.\tools\verify.cmd --bundle samples/be-001/bundle
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/bundle" } | Sort-Object Name -Descending | Select-Object -First 1).Name
.\tools\verify.cmd --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
.\tools\verify.cmd --bundle "evidence/$run/recovery/bundle"
```

在另一台机器验证时，复制可信的[独立脚本](tools/verify/main.py)及 `recovery/bundle` 内全部七个文件。控制器检查点通过可信方式单独传递，放在包外。核对传输摘要。在干净目录执行 `py -3 -I -B main.py --bundle bundle --checkpoint outside.json`，再省略检查点运行一次。报告写在包外。

退出 0 表示内部一致，仍需另查未决项。退出 1 表示数据不符或无效，退出 2 表示缺失材料或用法错误。无独立参照时末尾覆盖未知，[公开样本](samples/be-001/README.zh-CN.md)也遵守这一规则。详见[验证诊断](tools/verify/README.zh-CN.md)。

准备失败时先运行 `doctor` 对照版本。隔离启动失败时请使用允许建立临时配置文件的原生会话。保留失败现场，复测使用新目录。参阅[故障排查](docs/development.zh-CN.md)和[安全报告](SECURITY.zh-CN.md)。本轮实测进程中断，物理掉电、生产身份和其他平台仍待验证。
