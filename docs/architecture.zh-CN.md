# 架构与职责

[English](architecture.md)

命令路径有两条边界。受管变更的顺序只由内核决定，操作系统句柄只由适配器获取。插件在独立进程中运行，通过管道提交标量补丁建议。

| 包 | 职责 | 工作区内依赖 |
|---|---|---|
| [host-api](../crates/host-api/src/lib.rs) | 值类型、错误、确认位置以及 Codec、Platform、Journal 能力 | 无 |
| [breakengine-core](../crates/core/src/lib.rs) | 计划解析、注册、策略、因果上下文、状态投影与回放 | host-api |
| [breakengine-cli](../hosts/cli/src/entry.rs) | 测试部署、进程适配、编码、SQLite 和 CLI | core 和 host-api |
| [ball](../plugins/ball/README.zh-CN.md) | 配置规则和独立进程响应 | 无 |
| [contract-tests](../tools/contract-tests/Cargo.toml) | 实验宿主、故障提供者和显式登记的集成测试 | CLI、core 和 host-api |

[独立验证器](../tools/verify/README.zh-CN.md)只依赖 Python 标准库。Python 控制器另启进程运行验证器。宿主和读取器均不导入控制器。

## 启动与发布注册表

测试管理员从长度受限的清单新建项目。预检验证模式、版本、必需依赖和重复命令。按稳定实例顺序深度优先遍历，输出完整冲突路径。锁中包括策略、顺序、平台和构件摘要。预检不执行插件。

从 INIT 回放日志并核对锁、清单和外部检查点。会话起点确认后才写 LOAD_INTENT。逐一核对授权和构件身份，完成有上限的握手。命令先在内部暂存，READY 持久化后才整体可见。失败时移除依赖方，逆序停止已启动进程并清空注册。可选项失败会产生明确的降级结果。

## 一次受理

```mermaid
sequenceDiagram
    participant C as CLI
    participant K as Core
    participant J as SQLite
    participant P as AppContainer
    C->>K: invoke
    K->>J: ACCEPT
    J-->>K: 确认位置
    alt 超出范围
        K->>J: DENY
        J-->>K: 确认位置
        K-->>C: SCOPE_DENIED
    else 已获授权
        K->>J: INTENT
        J-->>K: 确认位置
        K->>P: 限长请求
        P-->>K: 暂存补丁
        K->>J: 复核授权并 COMMIT
        J-->>K: 确认位置
        K-->>C: 回执
        C->>K: poll
        K->>J: 复核订阅并 DELIVER
        J-->>K: 确认位置
        K-->>C: 通知
    end
```

图中略去了启动和故障恢复。ACCEPT 记录身份和收件事实，之后依次进行模式校验、授权、幂等查询和期望版本比较。插件执行期间不持有数据库事务。子请求可以先提交，随后父请求因版本过期而失败。各分支共享根调用预算。恢复先处理更晚的子意图，并保留根调用最近一次消耗。

COMMIT 记录包括投影状态、版本、结果、键绑定和事件。SQLite 在同一事务内写入该记录并更新控制行。回放重建索引，状态投影没有额外写入口。同步回执返回后再投递通知，投递时重新核对订阅。接收方可凭稳定事件编号识别重投。

## 状态与仿真边界

[基础机制](../crates/core/src/mechanisms.rs)登记有上限的标量布局。补丁不能新增字段或改变字段类型。摘要覆盖规范化权威状态，排除瞬时观察。显式逻辑时钟每步最多支持 64 条具名确定性随机流。对规范化的格式号、流名、种子、逻辑步和抽取序号计算 SHA-256，取前 64 位按大端解释。随机流只用于可复现仿真。系统时间和抽取操作都不会自动推进逻辑步。

配置演示不触发仿真步，也未接入渲染器、碰撞循环或模型。完整快照重放属于 [T11](testing.zh-CN.md#t11)。缺少的证据见 [ADR 0007](adr/0007.zh-CN.md)。

## 替换宿主证明的范围

T10 将同一已批准前缀交给独立的易失 Journal。两个宿主共用内核、真实构件和进程载体。替换实现只写自己的后缀。观察者确认 SQLite 末端不变，再以相同输入执行 SQLite 路径。逐条比较正文时排除宿主标识、时间戳、前摘要及绝对截止时间。外层和末端摘要、进程号也允许不同。回执、阶段次序和状态必须一致。实验覆盖 Windows 的存储替换边界，其他平台须另做实现和实测。
