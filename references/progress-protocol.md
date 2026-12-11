# Codex 看板进度协议 v1

## 开启标识与共享发送端

主动同步仅在 `scripts/sync_client.py probe` 返回 `active=true` 时开启。标识为 `codex-board-sync/v1`，运行租约及实例核对见 [sync-activation.md](sync-activation.md)。台账与PowerShell上报共用这一客户端，禁止业务技能各自实现网络与发件箱。活动事件仍使用version=1，与运行标识版本独立。

适用于主任务、子智能体及更深层协作。不要为了上报暂停业务任务，不要另起同一个正在运行的任务。被动采集继续工作；主动协议补充阶段、委派与工具执行语义。

## 接入

运行中的看板接收 `POST http://127.0.0.1:8766/api/progress`，返回 ACK 后立即向界面 SSE/桌面 IPC 推送。仅监听本机，拒绝其他网页来源；请求需要本应用生成的 Bearer 凭据。凭据位于 `%APPDATA%\Codex 协作看板\progress-connection.json`，辅助脚本自动读取，禁止将 token 写入聊天或进展文本。

推荐使用辅助脚本，无需安装 npm 包：

```powershell
& 'D:\code\codex-collab-board\scripts\report-progress.ps1' -ThreadId '<主对话 UUID>' -Type progress -Message '正在核对课程管理迁移差异，下一步验证权限路由'
```

子智能体优先使用自己的真实会话 UUID；无法取得 UUID 时使用稳定的协作路径（例如 `course/permissions`），不能每次随机生成 agentId。每次上报传相同 parentAgentId。主任务 agentId 默认等于 threadId。

```powershell
& 'D:\code\codex-collab-board\scripts\report-progress.ps1' -ThreadId '<主对话 UUID>' -AgentId 'course/permissions' -ParentAgentId '<主对话 UUID>' -AgentName '课程权限核对' -Type started -Message '收到权限迁移核对任务'
```

父节点必须先登记；真实子会话必须属于该主对话，不能伪装其他任务。不存在的协作路径会作为“主动上报节点”显示，与原生会话状态分开。

## 事件格式

```json
{
  "version": 1,
  "eventId": "一次事件的唯一 UUID，重试沿用原值",
  "threadId": "主对话 UUID",
  "agentId": "真实子会话 UUID 或稳定路径",
  "parentAgentId": "父节点 UUID 或已登记的路径",
  "agentName": "中文职责名称",
  "type": "progress",
  "message": "当前动作、已完成的结果、下一步或阻塞原因",
  "tool": "可选，仅工具名",
  "percent": 25
}
```

`percent` 可省略，只能来自明确的工作项计数，例如 2/8 项完成。禁止猜测进度、编造 ETA。主任务不能因某一个子智能体完成而上报 completed。

| type | 何时发送 |
| --- | --- |
| started | 开始一轮明确工作或子智能体收到任务 |
| progress | 阶段推进、发现或验证结果，附下一步 |
| delegated | 派发协作任务，说明负责节点与目标；子节点自行 started |
| tool_started | 实际调用重要工具前，仅工具名和目的 |
| tool_finished | 工具返回后，简短结果；不上传原始输出或参数 |
| heartbeat | 运行期间约 30–60 秒一次，无新进展也可发送 |
| blocked | 等待审批、依赖、网络或其他明确阻塞，说明恢复条件 |
| completed | 当前轮次/约定工作项实际完成，附验证结果 |
| failed | 执行确实失败，附简短可操作原因 |

每次重要动作和协作状态变化立即上报；正常工作约 30–60 秒合并一次简短 progress/heartbeat，避免逐 token 上报或为心跳增加无意义轮次。长工具不能插入心跳时，在工具开始/结束时上报即可。超过 5 分钟无心跳仅提示“待确认”，不能断定智能体死亡，更不能自动重复启动。

主智能体在派发指令里附本协议路径、根 threadId、父 agentId、子 agentId。子智能体遵循同一协议；若其执行环境无法访问本机，由主智能体根据收到的真实消息代报，并在 message 标注“主任务代报”。禁止捏造子智能体输出。

## ACK、离线与持久化

成功 `200 {accepted:true,duplicate:false,eventId:...}`；重复事件返回 duplicate:true，不重复展示。400 为格式或归属错误，401 为凭据错误，413 为大小超限。仅接受 16 KiB 请求，message 最多 1800 字符。

公共客户端先探测应用，再将事件写入 `progress-outbox/<threadId>/`；每轮仅发送当前对话最多20条，单请求最多2秒、整批发送最多6秒，逐条检查 `accepted=true` 与相同eventId后才移除。旧扁平队列仅迁移发送本对话的事件，其他对话队列不代发。每对话发送锁避免多写者重复清理；崩溃遗留锁一分钟后恢复。网络、401、429、5xx保留事件并停止本轮，后续工作边界重试，不忙循环。

400永久无效（例如self_parent、格式错误）和413移入可恢复的 `progress-rejected/`，附原因文件，继续发送后面的有效事件。400且retryable=true（parent_unavailable、采集尚未发现thread_unavailable）保留待发并继续父节点等其他事件；不通过修改身份关系绕过校验。服务端返回安全的code/retryable，旧版无错误码时兼容识别缺少父节点。拒收原文只保存在本机，不输出到对话。

报告返回activation和events统计；台账同步另返回plan注册状态。注册成功、事件ACK、SSE/IPC通知及屏幕视觉核验分别报告，不能把某一层成功当整条链路已验证。应用关闭时不继续积压心跳；重新打开后发送最新台账与已有有效待发事件。

服务端以接收时间排序，保留最近 7 天、最多 5000 条主动事件，重启可恢复；单节点界面显示最近 40 条。心跳不进入活动文字流。离线重放表示接收时间，不等于原始执行时间。看板不能让休眠、关机或耗尽额度的 Codex 自动继续执行，也不会绕过审批。

## 信息最小化

只上报业务摘要、阶段、父子关系和工具名。禁止 token、密码、源码全文、工具参数、原始命令输出、用户私密资料。该接口不是任意命令执行接口，不会改写 Codex 数据库。

原生子智能体优先使用真实会话 UUID 作为 agentId；只有尚无 UUID 时才使用稳定 agentPath。看板仅在同一主任务内按唯一的真实路径归并 UUID 与路径上报，显示名称不参与身份匹配。路径存在歧义时先核实 UUID，不通过改名或重建节点解决；原生运行状态优先于上报节点心跳。

## 阶段转换契约

阶段选择与工作项结果分开：current.phase 是正在进行的阶段，叶子 comparison/implementation/verification 是真实工作结果。checkpoint 显式 phase 必须指定或沿用真实 action/work_item 叶子；implementation 要求 comparison=done，verification 要求 comparison=done 且 implementation=done/not_required。自然推进先核实并 mark 上一阶段结果，再 checkpoint；脚本拒绝不一致且不写 state.json、CURRENT.md 或 history.jsonl，不自动把上一阶段标完成。

例如实施仍 running 时不能 checkpoint verification。实际实施完成后，先 `mark --id <叶子ID> --implementation done`（经核实无需变更则 not_required），再 `checkpoint --node <叶子ID> --phase verification --summary ... --stage 验收 --next ...`；验收此时仍保持 pending/running，不能因切换阶段变为 passed。需求明确同理先 mark comparison done 再切入 implementation。

已完成的阶段或已有 completed/blocked/failed 轮次不能通过 checkpoint 覆盖终态。真实新工作通过 resume/started 重开受影响项，保留审计与证据；普通阶段转换不用 resume，纯聊天不改台账。

## 同一对话续作契约

事件 version=1 与 codex-board-sync/v1 保持兼容。started 表示当前对话新一轮真实交付开始，不能因上一轮 completed 而忽略；纯聊天不发送续作 started。先写本轮受影响项和 current.phase/nodeId/stage，再注册台账、发送 started，并分别核对注册和事件 ACK。不能仅靠进度事件推断需求已明确或验收已通过。

台账 resume 保存 node.resumeHistory（可选兼容扩展）：time、reason、phase、previousNode、previousCurrent、baseline、resumedStatus。旧证据保留以供审计，已重开的 verification 不因旧证据存在而自动 passed。实施重开时验收回到 pending；只复验时保留实施结果，验收转 running。未受影响项及稳定 ID 不变。

新增范围解除 baseline.frozen，盘点完成必须显式 freeze；续作既有项不改变分母。totalPercent=null 仍表示最终范围未冻结，界面可独立按已登记计数显示实施/验收覆盖率并明确标注“已登记范围 · 盘点中”，不得向协议写入伪造最终百分比。

## 本轮收尾契约

用户验收反馈是明确的归账事件：确认与真实工作项/测试请求关联、证据支持的验收标准已满足时，先将原 pending/blocked 更新为 passed，并清除已经解除的阻塞备注；随后全范围核账并发送 finish。不得只在对话中报告成功，漏写验证状态或漏发终态。用户确认范围之外的未测项仍保留原状态。终态 ACK 后回读当前 threadId 的看板 planProgress 与 current.outcome，核对数量、百分比及阶段；不一致先修复同步链路，不把原生对话已结束当成验收证据。

结束交付前必须主动通知，不依赖原生轮次停止或界面空闲推断：先串行 mark 本轮叶子项的真实实施、验收与证据，完成范围核账，再 finish。current.outcome=completed/blocked/failed、finishedAt（本机带时区时间）、nodeIds（本轮叶子 ID 清单）是 v1 可选扩展，finish 同时清除 current.phase；nodeId 保留最后一个收尾项便于界面定位。

finish 仅发送对应的 completed/blocked/failed，不再发送 progress；completed 要求所选每个叶子已明确、已实施/无需变更、验收 passed 且有证据。blocked/failed 不自动改写叶子结果，须事先登记状态、在摘要与 next 说明原因和恢复条件。收尾清单不得遗漏本轮承诺项，也不能因一个子智能体完成就报告主轮次完成。

当前轮次活动结束与项目完成分开：收尾前全范围核账，历史 pending/running/failed 不能被所选已通过节点掩盖；可执行项继续工作，真正外部阻塞保留并使用 blocked 终态。只有范围已冻结、所有叶子实际验收通过才能上报 completed 并自然达到100%。界面“本轮结束”只表示活动终止，不能代替验收分账。finish 对漏掉的未验收项和未冻结范围拒绝 completed。

同步沿用先注册、事件队列及 ACK 机制。finish 未确认时使用 sync 重试，sync 根据持久化 outcome 重发终态；应用离线也保留该终态供恢复，不用 progress 代替。重开工作时 resume 清除 outcome/finishedAt/nodeIds，started 切入新轮次。最终回复之前核对 plan registered、accepted 与 pending=0，未收到确认只能报告待同步。
