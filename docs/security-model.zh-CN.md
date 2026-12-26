# 安全模型与证据边界

[English](security-model.md)

本地演示信任测试管理员、CLI 构件、Windows 内核、SQLite 库、宿主存储和控制器。清单、业务消息和插件进程按不可信输入处理。验证器须通过独立于待查包的可信途径取得。

## Windows x64 实测边界

| 边界 | 控制措施 | 证据和限制 |
|---|---|---|
| 部署 | 固定内置样例清单、临时 `be-test-*` 项目，计划绑定可执行文件的实际 SHA-256。 | T01、T07。deployment-owner 是测试身份。能控制同一可信桌面的人均可操作此测试环境。 |
| 授权 | 对声明、精确测试批准、部署许可、会话上限与父资源求交。分发和提交前读取当前持久授权。 | T03、T07、T09。独立进程在受控屏障处撤权。未接入生产身份提供者或签名分发。 |
| 进程 | 创建零能力的独立 AppContainer 配置文件，指定子进程的两个管道端，挂起创建，在恢复线程前核对令牌 SID、能力数量和作业归属。 | T08 及 architecture/isolation.json。禁止退回隔离更弱的载体。参阅微软 [AppContainer 概述](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation)和[启动属性](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute)。 |
| 文件 | 在独立目录暂存核过摘要的构件。容器仅获该目录读和执行权限，保持不共享写入和删除的读句柄。插件不接收项目路径和日志句柄。 | 独立探针对合成私有文件的读、写及在本目录创建文件均返回 Win32 拒绝访问（5）。其他 ACL、共享资源和容器可见的系统资源超出证明范围。 |
| 网络 | 不申请网络能力，测试不调用互联网服务。外部效果用内存中的受控目标模拟并扣留确认。 | 已核对令牌能力。未抓包、未修改防火墙，也无法保证所有环境的出站行为。联网准备和 Git 传输位于验收之外。 |
| 资源 | 每作业 1 个进程，进程内存 128 MiB，最后的作业句柄关闭时清理，RPC 上限 16 KiB，每次交换有截止时间。 | 原生崩溃、超长帧头和超时测试核对退出与回收。见[作业限制](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-setinformationjobobject)。未认证 CPU、磁盘配额或内核加固。 |
| 存储 | 业务单写者，撤权有独立入口。SQLite 立即事务核对游标、前驱、受管版本和授权。 | T04、T05。如果数据和全部参照同时被控制，整链仍可能被替换。没有设备外见证。 |

## 运行前提

在本地 NTFS 目录使用独占写入租约。工作数据库不放同步共享盘，不跨机器并发使用。当前用户、上级目录和审计文件须受可信控制。测试可识别已覆盖场景下的同用户改动，无法阻止同用户的所有篡改。真实执行入口不加载测试提供者或故障开关。

进程适配器构造最小环境，仅包含系统路径和指向暂存目录的临时路径。正常清理仅涉及自己创建的暂存文件和临时配置文件。强制终止可能绕过清理，中断现场须置于一次性根目录内。参阅[配置文件 API](https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-createappcontainerprofile)和[实现](../hosts/cli/src/sandbox.rs)。

## 材料处理

仅使用合成键和目标。结构化输入可能被完整记录。脱敏覆盖未知结构及已知的测试标记。合法字段仍可能夹带敏感信息。模式扫描只能辅助人工审查。证据、检查点、评审原件、工具缓存和调试日志均不提交到公开仓库。[最小样例](../samples/be-001/README.zh-CN.md)不附可信检查点。参阅[安全报告流程](../SECURITY.zh-CN.md)。
