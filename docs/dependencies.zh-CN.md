# 依赖与许可审查

[English](dependencies.md)

[Cargo.lock](../Cargo.lock) 固定构建。[dependencies.json](dependencies.json) 是机器可读清单，覆盖 37 个注册表包和内嵌 SQLite 合并源码。逐包登记版本、用途、来源、归档摘要、许可表达式、许可文件摘要、NOTICE 检查结果及构建脚本摘要。[工作区](../Cargo.toml) 声明 Apache-2.0 且禁用发布。保留[许可原文](../LICENSE)。

## 范围

内核仅可到达本仓库的 host-api，外部包白名单为空。CLI 用 serde 和 serde_json 严格解码，sha2 计算 SHA-256，rusqlite 及内嵌 SQLite 存储，windows-sys 调用平台接口。插件使用 serde_json，测试包通过 syn 检查 Rust 语法。元数据检查包括条件、可选、开发和构建依赖。

| 注册表原始许可声明 | 数量 |
|---|---:|
| MIT OR Apache-2.0 | 26 |
| MIT/Apache-2.0 | 4 |
| MIT | 3 |
| Zlib | 1 |
| Unlicense OR MIT | 1 |
| Apache-2.0 OR BSL-1.0 | 1 |
| (MIT OR Apache-2.0) AND Unicode-3.0 | 1 |

八个带构建脚本的包为 generic-array、libc、libsqlite3-sys、proc-macro2、quote、serde、serde_core 和 serde_json。SQLite 3.50.2 的版本与源码摘要独立于 Rust 绑定记录。准备分发时另查 [SQLite 上游声明](https://www.sqlite.org/copyright.html)。

## 变更复核

执行[离线检查](development.zh-CN.md)。[licenses.py](../tools/licenses.py) 核对锁文件与 Cargo 元数据、计算实际缓存归档摘要并检查解压后的许可文件。来源变化、许可缺失、未登记的 NOTICE、归档变化或清单漂移均会失败。本次在 37 个解压包中未发现另以 NOTICE 命名的文件。文件名扫描无法确认全部分发义务。

分发二进制前还须复核目标平台实际依赖图、多选许可、Unicode 数据条款、内嵌 C 源码、其他文件中的声明以及工具链运行时条款。结论单独记录。本清单没有授予发布许可、法律核准或依赖政策批准。参阅 [ADR 0002](adr/0002.zh-CN.md)。
