# 肇枢开发文档集

[English](README.md)

首次运行从[快速开始](../README.zh-CN.md)进入。排查失败先打开对应运行的 summary.zh-CN.md，再按[验收矩阵](testing.zh-CN.md)中的编号定位。评审从[负责人复核清单](review.zh-CN.md)开始。主文档使用英文，每篇附简体中文版。

## 从这里开始

- [BreakEngine · 肇枢](../README.zh-CN.md)
- [构建与操作本地测试宿主](development.zh-CN.md)
- [架构与职责](architecture.zh-CN.md)
- [CLI、进程消息与回执](protocol.zh-CN.md)
- [球配置插件](../plugins/ball/README.zh-CN.md)

## 复现与验证

- [验收矩阵与证据索引](testing.zh-CN.md)
- [搬运并复核完整运行](evidence.zh-CN.md)
- [固定验收输入与反例](progress/test-plan.zh-CN.md)
- [恢复手册与 BE-001 报告](recovery.zh-CN.md)
- [离线验证导出包](../tools/verify/README.zh-CN.md)
- [BE-001 只读样例](../samples/be-001/README.zh-CN.md)
- [安全模型与证据边界](security-model.zh-CN.md)
- [依赖与许可审查](dependencies.zh-CN.md)

## 维护与复核

- [BreakEngine 地基实现映射](../BREAKENGINE_CONTRACT.zh-CN.md)
- [BreakEngine 工程纪律](../AGENTS.zh-CN.md)
- [参与 BreakEngine 开发](../CONTRIBUTING.zh-CN.md)
- [安全报告流程](../SECURITY.zh-CN.md)
- [资料来源与差异](history/README.zh-CN.md)
- [BreakEngine 地基工程交接](progress/BE-001.zh-CN.md)
- [地基变更记录](changes.zh-CN.md)
- [负责人复核清单](review.zh-CN.md)
- [架构决策登记](adr/README.zh-CN.md)

## 12 份候选架构决策

- [0001 · 内核与领域边界](adr/0001.zh-CN.md)
- [0002 · Rust 与依赖策略](adr/0002.zh-CN.md)
- [0003 · 隔离与载体顺序](adr/0003.zh-CN.md)
- [0004 · 命令与幂等](adr/0004.zh-CN.md)
- [0005 · 能力与审批](adr/0005.zh-CN.md)
- [0006 · 审计协议与恢复](adr/0006.zh-CN.md)
- [0007 · 仿真与状态格式](adr/0007.zh-CN.md)
- [0008 · 接口与语言绑定](adr/0008.zh-CN.md)
- [0009 · 启动器和信任起点](adr/0009.zh-CN.md)
- [0010 · AI 与隐私](adr/0010.zh-CN.md)
- [0011 · 事件与并发](adr/0011.zh-CN.md)
- [0012 · 发布与迁移](adr/0012.zh-CN.md)

## 机器可读材料

[用例清单](../tests/requirements.json) · [依赖清单](dependencies.json) · [固定输入](../tests/fixtures/requests.jsonl) · [许可原文](../LICENSE)
