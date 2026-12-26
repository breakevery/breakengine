# 构建与操作本地测试宿主

[English](development.md)

[快速开始](../README.zh-CN.md) · [CLI 协议](protocol.zh-CN.md) · [诊断和恢复](recovery.zh-CN.md)

## 联网时一次性准备

在 NTFS 上使用 Windows x64，安装 MSVC x64 C++ 工具和 Windows SDK。准备含 sqlite3 的 Python 3.11+、克隆所需的 Git 以及 MSVC 目标的 Rustup。PowerShell 直接调用原生程序。本次开发使用 Windows 11 构建 26300、MSVC 14.52、SDK 10.0.26100 和 Python 3.12.14。以上是实测配置，尚未验证最低 Windows 版本。

```powershell
git clone -b foundation/be-001-g1 https://github.com/breakevery/breakengine.git
Set-Location breakengine
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

也可以将同一源树的归档解压到路径较短、可写的本地空目录。包含 `Cargo.toml` 的目录为仓库根。控制器要求归档和解压后的注册表源码在同一 Cargo 主目录内。保留 `Cargo.lock`，核对内容见[依赖审查](dependencies.zh-CN.md)。

启动器可使用 `.local/python/Scripts/python.exe` 以及配套的 `.local/rustup` 与 `.local/cargo`。这些本机工具不入库。如果当前 PowerShell 已允许执行脚本，可以执行 `. .\tools\env.ps1` 后直接运行 Cargo。CMD 启动器无需更改执行策略。标准安装也可使用 `python -B tools/foundation.py`。

## 离线验收

```powershell
.\tools\foundation.cmd doctor --offline --jobs 2
.\tools\foundation.cmd check --offline --jobs 2
```

确认 `missing` 为空。Doctor 读取元数据，探测 SID 派生与作业对象创建。真正的令牌、内存限制、作业归属、文件访问和进程终止在后续隔离测试中核对。check 使用全新且用完即清理的构建目录，因此结束后 doctor 仍可能显示 `built=false`。用 demo 将调试构件保留在常规输出目录。

CI 先单独联网准备，再执行同一个 Python 控制器。控制器设置 `CARGO_NET_OFFLINE=true`、`RUSTUP_AUTO_INSTALL=0` 并关闭增量编译。下列 Cargo 命令可逐条诊断，完整结果还需要控制器的独立进程测试。

```powershell
cargo fmt --all -- --check
cargo metadata --format-version 1 --all-features --locked --offline
cargo build --workspace --locked --offline --jobs 2
cargo clippy --workspace --all-targets --all-features --locked --offline --jobs 2 -- -D warnings
cargo test --workspace --all-features --locked --offline --jobs 2
```

## 手动核对测试部署

先运行 `.\tools\foundation.cmd demo --offline --jobs 2`，生成调试构件，宿主程序旁包含 `ball.exe`。以下示例新建一次性测试目录，无法通过选项指定持久用户工程。

```powershell
$bin = if ($env:CARGO_TARGET_DIR) { Join-Path $env:CARGO_TARGET_DIR debug } else { "target\debug" }
$hostExe = Join-Path $bin breakengine.exe
$project = Join-Path ([IO.Path]::GetTempPath()) ("be-test-manual-" + [guid]::NewGuid().ToString("N"))
$opts = @("--project", $project)
& $hostExe init-test @opts
$preview = & $hostExe plan @opts | ConvertFrom-Json
$preview | ConvertTo-Json -Depth 12
```

检查实例 `example.ball`、唯一的草稿权限、待执行文件的摘要、无锁差异及 `NO_APPROVAL`。仅针对这个临时测试样本，批准预检所示的具体计划。前两行对应 R1、R2。直接发送第三行将正常提交新值，重现中断请使用恢复控制器。

```powershell
& $hostExe approve-test @opts --as deployment-owner --plan $preview.plan
Get-Content -Encoding UTF8 tests/fixtures/requests.jsonl | Select-Object -First 2 | & $hostExe run @opts
& $hostExe status @opts
& $hostExe export @opts --out (Join-Path $project bundle)
.\tools\verify.cmd --bundle (Join-Path $project bundle)
& $hostExe revoke-test @opts --as deployment-owner
& $hostExe plan @opts
```

最后一次预检应显示 `REVOKED`。手动导出的包没有独立检查点，随后发生的撤销也在该导出的范围外。手动项目保留在 TEMP 以供核对，复跑时更换新目录。

## 保持验收要求不变的排错方法

| 症状 | 核对项 |
|---|---|
| 缺少编译器、SQLite C 构建错误或链接失败 | 核对 MSVC x64、SDK 库、TEMP 空间和 rustc 目标。 |
| 离线元数据或归档摘要不符 | 核对当前 Cargo 主目录。联网时按核准锁文件重新准备，保留不符的材料供复核。 |
| AppContainer 启动失败或访问被拒绝 | 核对原生会话账户、临时配置文件创建和作业对象支持。开发时外层沙箱嵌套曾返回 Win32 87。禁止关闭隔离。 |
| 验证输入无法设为只读 | 使用具有正常所有者权限的本地 NTFS 临时目录。独立读取测试会实测写入被拒绝。 |
| PROJECT_BUSY | 保留现有写入者，只读查询状态，待其关闭后核对最后检查点，再决定恢复。 |
| check 后找不到可执行文件 | 运行 demo 或常规锁定构建。禁止把旧构件批准复用于新程序。 |
| 验收期间源文件发生变化 | 保留失败目录，在稳定源树上复跑。比较 `sources.json` 和 `environment.json`。 |

除 doctor 外，每次运行以新编号保存。查阅 `results.json` 中具体命令和预期故障码。测试输入、临时数据库及授权材料留在本机。请勿把完整输出目录上传到公开问题。
