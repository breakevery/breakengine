# BreakEngine · 肇枢

[English](README.md)


一个万物皆插件的通用图形引擎内核。

Breakevery 地基工作区提供本地无界面命令总线、Windows 进程适配器、示例配置插件和独立验证器。本轮为工程候选，批准、冻结接口与发行分别留给负责人决定。

## 离线快速开始

把源码快照解压到一个空目录，在包含 Cargo.toml 的目录打开 PowerShell。使用 Windows x86_64、MSVC x64 C++ 工具集与 Windows SDK、Rust 1.88.0 及 rustfmt 和 Clippy、带 sqlite3 的 Python 3.10 以上版本和完整 Cargo 缓存。运行环境需支持原生 Windows AppContainer。无需账号、显卡、在线模型或外部数据库。

若工具链和依赖缓存尚未备好，断网前执行一次准备。

```powershell
rustup toolchain install 1.88.0 --profile minimal --component rustfmt,clippy
cargo fetch --locked
```

随后离线运行。每次演示和恢复均使用新的临时项目，doctor 仅读取环境。

```powershell
py -3 tools/foundation.py doctor --offline --jobs 2
py -3 tools/foundation.py demo --offline --jobs 2
py -3 tools/foundation.py recovery --offline --jobs 2
```

等价入口为 `./tools/foundation.cmd recovery --offline --jobs 2`，优先使用工作区局部 Python 环境。控制器也能识别 .local/rustup 与 .local/cargo。不需要修改 PowerShell 执行策略。

成功时看到 M2.business 和 M2.restart 两项 PASS。核对业务分发依次为 1、0、1，事件 1，版本 8、speed 2、v 0，未增加命中，无未决请求。测试在屏障处主动终止进程，不涵盖设备掉电。

## 独立验证

只搬运 tools/verify/main.py 及 recovery/bundle 下的七个文件到干净目录。独立观测的检查点需另行保管，搬运前对照摘要。在本仓库核对最近一次恢复可执行以下命令。

```powershell
$run = (Get-ChildItem evidence -Directory | Where-Object { Test-Path "$($_.FullName)/recovery/bundle" } | Sort-Object Name -Descending | Select-Object -First 1).Name
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle" --checkpoint "checkpoints/$run/recovery.json"
py -3 -I -B tools/verify/main.py --bundle "evidence/$run/recovery/bundle"
```

退出 0 表示所给材料内部一致，仍须单看未决请求和覆盖范围。退出 1 表示不匹配或数据非法，退出 2 表示缺件或调用方式不对。没有外部参照的完整前缀只能报告链尾覆盖未知。禁止从可疑包内取值替换冲突的检查点。
