# 参与 BreakEngine 开发

[English](CONTRIBUTING.md)

先读[工程纪律](AGENTS.zh-CN.md)、[候选契约](BREAKENGINE_CONTRACT.zh-CN.md)和[开发指南](docs/development.zh-CN.md)。使用独立分支，先运行 `git status -sb`。保留无关修改和历史输入。

1. 在变更说明中列出相关不变量和测试编号。修复缺陷时，先保存最小合成反例和预期结果。
2. 依赖方向指向 [host-api](crates/host-api/src/lib.rs)。测试故障放在 [contract-tests](tools/contract-tests/) 或 Python 控制器中。真实入口须独立运行。
3. 锁定每项依赖改动，说明来源、许可、构建脚本和传递依赖差异。对 [dependencies.json](docs/dependencies.json) 的改动另做独立复核。
4. 按字节保留历史向量。协议变化另拟新版本和 [ADR](docs/adr/README.zh-CN.md)，附迁移、故障和回退办法，交负责人裁决。
5. Markdown 以英文为主，附命令和边界等价的 `.zh-CN.md` 中文版，两版都从[文档索引](docs/README.zh-CN.md)可达。同步更新[交接记录](docs/progress/BE-001.zh-CN.md)。
6. 原生 Windows 执行 `.\tools\foundation.cmd check --offline --jobs 2`。保留运行编号、源树摘要和各失败项。公开变更只提交审核过的最小复现材料。

复核时说明变更内容、错误如何暴露以及怎样在保留用户数据的前提下回退。写清未测平台和待决项。禁止关闭控制或吞掉预期错误。敏感问题按[安全报告流程](SECURITY.zh-CN.md)处理。
