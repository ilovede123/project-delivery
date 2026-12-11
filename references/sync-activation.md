# 同步开启与组合契约

project-delivery 的看板适配部分是共享数据同步层。迁移、代码、验收等技能仍负责自己的业务流程；只向该层提交真实范围、当前阶段、工作项状态、证据和下一步。技能更名不改变 codex-board-sync/v1 协议和既有台账位置。

## 应用与客户端

标识：`codex-board-sync/v1`。文件：`%APPDATA%/Codex 协作看板/board-sync-active.json`，字段为 `version=1 / marker / app=codex-collab-board / instanceId / enabled / endpoint / statusEndpoint / updatedAt / expiresAt`。文件不含token。凭据仍在 progress-connection.json，不得输出。

监听8766成功后发布，15秒刷新，45秒失效；正常关闭写enabled=false，旧实例不覆盖新实例的租约。客户端在工作边界调用 scripts/sync_client.py probe，同时核对文件与GET /api/sync-status的标识、实例ID和开启状态。运行服务但暂未被用户聚焦仍算开启；关闭应用、崩溃、端口异常都暂停主动同步。

没有标识文件的旧版本可检查/api/snapshot中的应用身份，返回legacy_live_app以便渐进升级。存在已过期、关闭或不匹配的标识时不能走旧版回退。新后端需要在应用重新启动后生效；不要谎称改源码就更新了正在运行的主进程。

## 业务技能接入

1. 开始/恢复先读项目自有CURRENT.md及当前工作项，确认主对话UUID（优先CODEX_THREAD_ID与会话cwd核对，不使用全局最新会话）。
2. 执行业务工作，并仅将结果写入已确认范围的台账；离线也保存。
3. 开始、阶段切换或约30–60秒合并结果时probe；active=true则调用ledger.py默认同步或公共report客户端，false则继续业务。
4. 稳定字段为 `current.phase= comparison / implementation / verification`，中文stage用于业务表述，nodeId表示当前项；不能从“下一步验收”推断已处验收。
5. 一批变更先offline mark，再checkpoint --phase，并同步一次。数字由冻结分母下叶子项计数计算，不从百分比事件、动画帧或智能体数量推导。
6. 主线程归账，子线程只交回独立证据。开始和结束事件都使用稳定agentId，子节点parent省略时规范化为主任务；禁止自引用。

此约定不提供无人运行时的唤醒或自动后台代理。技能描述支持正常自动发现；未来新业务技能在入口引用本契约即可，不复制网络及发件箱逻辑。
