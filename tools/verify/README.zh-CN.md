# 离线验证导出包

[English](README.md)

[main.py](main.py) 是独立的 Python 3.11+ 标准库读取器，只读打开输入，不调用宿主、不加载项目代码，也没有修复模式。请使用可信副本，隔离导入并禁止写入字节码。报告保存在输入目录外。

```powershell
py -3 -I -B tools/verify/main.py --vector tests/fixtures/audit_0001.bin
py -3 -I -B tools/verify/main.py --vector tests/fixtures/g1_0001.bin
py -3 -I -B tools/verify/main.py --bundle samples/be-001/bundle
```

验证新导出时，将脚本复制到干净目录并命名为 `main.py`，七个附件放在 `bundle/`。通过独立方式传递控制器保存的可信检查点，命名为 `outside.json`。没有参照时省略该选项，保留覆盖未知的结论。

```powershell
py -3 -I -B main.py --bundle bundle --checkpoint outside.json
py -3 -I -B main.py --bundle bundle
```

## 解读单条 JSON 输出

| 字段 | 含义 |
|---|---|
| internal、checks | 检查规范字节、序列、前摘要、内容、阶段转换、授权绑定、状态与导出视图。未执行到或不适用的检查保持 unknown。 |
| records_checked、first_error | 已验证记录数和首个诊断，位置使用从 1 开始的记录号或附件名。 |
| business_replay | 从已提交输入重算。含脱敏拒绝时仅对可见的提交作出判断。 |
| checkpoint_coverage | 匹配的检查点只覆盖到自身序号。参照超出包尾时能发现截断。 |
| tail_coverage | 仅当外部独立参照恰好止于当前末端时才匹配。无参照的自洽前缀仍然末尾未知。 |
| unresolved、unclosed_session、missing_attachments | 操作前逐项检查。内部一致的现场仍可能存在合法的未决工作。 |
| external_effects | 读取器没有外部见证，始终标为未知。 |
| input_files_unchanged | 验证前后 SHA-256 一致。验收控制器还会对一次性读取副本禁止写入和创建。 |

退出 0 表示输入内部一致，1 表示无效或不一致，2 表示缺少附件或用法错误。参数解析错误输出到标准错误。未知版本、重复键、断链、非法阶段、不兼容清单、包内自报检查点和导出视图变化都会失败。禁止用可疑包中的值替换不匹配的参照。

单个附件最多 64 MiB，链中单行最多 128 KiB。本版覆盖单段链、实验性标量部署和两个固定向量。内存随输入增长。非可信数据与可信脚本须分开保存。见 [ADR 0006](../../docs/adr/0006.zh-CN.md)、[样本](../../samples/be-001/README.zh-CN.md)和 [T06](../../docs/testing.zh-CN.md#t06)。
