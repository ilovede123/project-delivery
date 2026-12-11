# 原生问答同步契约与自定义备选

默认保持 Codex 原生提问方式不变。大模型不需要先调用 decision_client 创建问题；Python 采集真实原生待决请求，自动转成看板最高层问答弹窗。看板提醒的提交完成、原生真实答案和依赖答案的业务继续分别处理。

## 当前实现与验证边界

Python 自动采集原生 call；回答助手按真实会话 UUID 导航，必要时使用严格唯一侧栏回退，随后重新核对目标宿主、同一原题及控件。侧栏重名、请求不唯一或内容不匹配时不猜测操作；审批卡、多问题等未验证形态不套用普通单题流程，应保留待决并引导到原生界面。diagnose 只读取、报告，零点击、零输入、零提交。

Python 全局 Windows 窗口互斥跨进程保护整笔导航、填写、单次提交及交付确认，避免不同服务实例互抢原生窗口。锁忙返回 busy 且零动作，不排队、不自动重发；异常退出由系统释放互斥。

普通单题选择、可选跳过、纯文字及看板关闭已有真实复测证据。新增跨会话隔离请求 `call_20b533217c6f451b9a98d8b0d9759279` 已完成选项加完整备注的一次提交：HTTP 200、accepted:true、resolution:native-ui-submitted，耗时 8862ms，证明类型 native-user-message-delivered；返回时 nativeAnsweredIds 尚未更新，不等待模型或 turn 结束。证据见项目 `work/native-cross-thread-delivery-acceptance-20261013.md`。该结果覆盖本次源码的隔离服务，现有 Electron 主进程需重新加载才使用新分支，不将旧进程或未验证审批、多题推广为通过。分别核验以下层级：

1. 控件调用：UIA 返回不能证明输入或选择实际生效。
2. 实际输入/选中：精确重读同原题输入内容或选中状态；不把用户文本解析为快捷键，也不使用剪贴板。
3. 原生提交回执：同 call 原卡 Send→Send update、官方 lastSubmission 与本次精确输入可构成 UI 观察证明；正常成功时原卡也可能立即关闭，未必能观察到 Send update。此时可用下面的 native-user-message-delivered 官方交付证明，不把卡片消失本身当成功。
4. 原生真实答案：同 threadId + callId 的 NativeUserQuestionReply/采集匹配答案事实。它用于确认实际回答和继续依赖该决策的业务，不作为关闭看板提醒的前置条件。

## 提交完成即关闭看板提醒

用户要求原生界面已完成提交后立即关闭看板，不等待模型恢复或 raw 回答日志。仅同 call、submitted:true、nativeUiSubmitted:true 且非全 skipped 时，ActivityService 返回 `{accepted:true,id,resolution:'native-ui-submitted'}` 并隐藏该提醒；该结果表示已核实的原生提交回执；回执既可能来自原卡 UI 观察，也可能来自精确官方 user reply 交付，按证明类型陈述。前端局部 reminderDismissed 只管理提醒，原 raw pending 保留，不写 nativeAnsweredIds、不伪造 answered/cancelled/consent，后台继续读取同 call 的真实回答。

单独 submitted/accepted、控件点击或卡片消失不足以使用此契约。没有已核实提交回执的实际发送仍返回 accepted:false/pending:true，显示“已执行发送，正在等待 Codex 确认…”，保留提醒并禁止重复发送；严格 samecall + dispatched:true + dispatch_unconfirmed + post_dispatch 的结果也只表示发送待确认。普通输入前错误、错误 call 或全跳过不能冒充原生提交完成。幂等确认不能再次输入或点击。

普通原生单选点击会即时提交，选中后不能再写备注或二次点击 Send；选项加备注时改用一次自由文本输入并一次发送，保留选项与用户补充内容。文本通过真实 Unicode 键入唯一原题 Edit；需要单行输入时使用可逆规范化并精确核对，不丢失或改写用户原意。preflight 已是 Send update/已提交卡时不修改草稿、不点击发送更新，不把上一轮状态冒充本次新提交。

依赖实际决策的工作仍要读取同 call 的真实答案后继续。sidecar 回执只管理看板提醒，不能凭提醒消失批准操作或选择默认答案；若证明来自 native-user-message-delivered，则官方原记录自身是实际交付证据，但不能用 sidecar 改写 raw status。仅 UI 观察证明可以称“已提交”，不能称“真实答案已确认”；只引导用户到原生界面、未实际回传时仍显示“请在 Codex 回答”。

## 官方 user reply 交付证明

`native-user-message-delivered` 必须来源于目标原会话唯一 JSONL：在本次动作前记录 offset，仅检查本次动作 offset 后新增的官方 user reply；匹配同一原生 tool、同 call、问题 index=0，且 answer 与本次精确 normalized answer 完全一致。已有旧答案、其它会话/工具/call/题号、相似正文或单独日志文件变化不能作本次交付证明；不写官方日志或生成伪造记录。

该证据证明官方已交付本次答案，不需要等模型开始运行、恢复思考或 turn 结束。它可在原卡成功后立即关闭、无法观察 Send update 时确认提交，持久回执注明该证明类型，不宣称所有回执都只是 UI 观察。卡片 gone 但无 UI 提交证明或匹配官方交付证明仍不能通过，保留 pending 防重发。sidecar 仍是提醒回执，不代替官方答案记录，也不用于业务审批。

## 原生空跳过与真实回答分离

本机官方 appPrimary 的 Skip 清空草稿；普通单题无非空草稿时进入本地关闭状态。真实发送过滤非空 answer，空跳过不调用 send_user_message_async_question，不生成 NativeUserQuestionReply。这是已核实的本机实现语义，不把内部符号推广为跨版本 API。

合法 optional 全跳过、同 call 原卡确实闭合并保存 verifiedNativeDismissed 回执后，助手返回 nativeDismissed:true 与原 nativeCallId。ActivityService 仅全部答案 skipped:true 且关闭回执匹配同 call 时返回 `{accepted:true,id,skipped:true,resolution:'native-ui-dismissed'}`，从快照隐藏提醒。原 native_pending 未答事实保留，Reader 只将展示状态标为 historical，不填 nativeAnsweredIds，不伪造 answered/cancelled/consent。该回执只确认关闭，不确认决策答案，不能批准或恢复依赖真实答案的工作。

普通答案、部分题有实际答案、必填跳过、错误 call 或单独 submitted/accepted 不能使用全跳过关闭语义；普通已提交答案使用上面的 native-ui-submitted 契约。历史永久失效须 mode=verify_availability 独立核实；回答定位中暂未找到原题、会话未打开或单独卡片消失不能直接判 expired，也不能据此删除提醒。diagnose 仍零操作。

## 原生待决请求自动采集与回传

- 按真实 threadId + callId 关联同一原生请求，保留问题 ID、原文、选项、输入与约束；不按相似文案猜关联，不发新消息替代回答原请求。
- availability=current/historical 是展示状态，独立于真实 status。按最新原生调用（含已答）确定 current；旧未答保留历史、不自动弹窗、不计当前阻塞提醒，不能改成 answered/cancelled 或代表同意。日志工具调用文本不等于有效原生回答句柄，不能伪造句柄或改 Codex 数据库。
- 前端当前请求 ID 变化同步清旧 error；迟到失败仅 sameid 展示，不污染新题。已核实提交回执立即关闭提醒，raw pending 和用户答案事实不被本地展示状态覆盖。
- 自动捕获、原文弹窗、原生 UI 提交和真实答案分别报告。提交验收核同原题精确输入、Send→Send update UI 证明或 native-user-message-delivered 官方交付证明、匹配 call 回执、API native-ui-submitted 与看板关闭，不等待模型恢复或 turn 结束；业务继续读取同 call 实际答案。隔离测试和旧场景不能替代新真实请求证据。
- 空跳过单独验收原卡关闭、同 call 回执、API skipped resolution、提醒隐藏与原未答事实保留，不称回答链路。原生自行回答后采集同步真实结束，不重复弹出旧问题。

## 自定义或测试备选的发起及恢复

仅在用户明确要求自定义问答或隔离测试时使用 decision_client。它独立于原生 `request_user_input`，其返回 UUID 和 answered 状态只证明自定义通道回答，不能作为原生请求已接受答案的证据。

1. 用现有 `sync_client.py probe` 核对运行租约及应用实例，active=true 才使用问答桥接。生产问答接口必须已随现有看板后端加载；更新代码后尚未重启旧后端时，不能把前端演示当成接口已生效。不自动占用 5173 或启动/重启开发环境。
2. 把待确认问题写到项目工作目录的 UTF8 JSON 文件，保存问题与选项原文。1–3 个问题；每个问题采用稳定且唯一 id，选项 label 不重复。问题默认可选，只有明确必须获得选择或输入时才设置 required:true，不为强迫用户填写补充说明而设必填。真实 threadId 来自当前主对话，不能使用其它会话的 ID。
3. 存在独立工作时 `start` 只提交并保存返回 UUID；先推进独立工作，需要答案时再 `resume`。必须马上等待时用 `ask`，它先创建再等待；脚本默认等待 300 秒，可用 `--timeout` 设较短有界等待。执行工具需允许返回运行中 session，避免整个调用长时间阻塞沟通。
4. 只在 stdout `status=answered` 后读取 answers 并继续相应工作。`pending` / 超时 / 断线不是任何选项的默认选择。记录 UUID，后续用 resume 查询原问题，不能每次轮询都重新 ask。
5. HTTP 错误、接口未加载或本机连接失效时，保留可恢复 ID 及阻塞条件；可使用已可用的正常用户询问渠道。原生工具请求不重复转换成自定义问题，不把本通道提交结果伪装为原请求 ACK。

```text
python -X utf8 <本技能目录>/scripts/decision_client.py start --thread <真实主对话UUID> --file <问题JSON绝对路径>
python -X utf8 <本技能目录>/scripts/decision_client.py ask --thread <真实主对话UUID> --file <问题JSON绝对路径> --timeout 30
python -X utf8 <本技能目录>/scripts/decision_client.py resume --id <返回的UUID> --timeout 30
```

## 自定义备选输入文件

显式自定义问题可使用类似 `request_user_input` 的结构，将 header 作为展示标题，保留问题与选项文案；这不等于捕获或替代原生请求：

```json
{
  "context": "当前模块 · 保存行为",
  "questions": [
    {
      "id": "save-policy",
      "header": "保存方式",
      "required": true,
      "question": "保存动作采用哪种方式？",
      "options": [
        {"label": "方案一", "description": "沿用现有交互。"},
        {"label": "方案二", "description": "增加用户确认。"}
      ]
    },
    {"id": "acceptance", "header": "验收要求", "question": "请填写验收重点。"}
  ]
}
```

也支持异步单题对象 `{title,question,options:["方案一","方案二"]}`；无显式 id 时生成 question-1。未提供 question 时可用 prompt 或 title；无 options 为自由文本。标题和原问题不应被压缩改写成含义不同的内容。

## 自定义备选响应合同

提交到现有本机 `/api/decisions` 使用 progress 连接配置的 Bearer，仅接受同 UUID 的 accepted ACK。轮询 `/api/decisions/:id` 单次最多 2 秒、约 1 秒间隔；脚本固定现有本机 BASE，不输出 token。

```json
{"status":"pending","id":"返回UUID","reason":"timeout","resume":"resume --id 返回UUID"}
```

```json
{"status":"answered","id":"返回UUID","answers":[{"id":"save-policy","answer":"采用方案一","selected":"方案一"},{"id":"acceptance","answer":"重点检查保存后的重读回显"}]}
```

ask 校验回答 ID 与问题逐一匹配；后端验证选项合法、全部问题有正常回答或明确跳过记录。重复创建同 ID/同内容和重复同答案均幂等；不同内容不能占用原 ID，不同答案不能覆盖已回答结果。pending 和 answered 持久化，服务重建后可按原 UUID 恢复。

可选问题允许明确跳过：`{"id":"acceptance","answer":"","skipped":true}`。Python 原样回读 skipped，不能把它转换为默认选项或同意。无回答且无 skipped 的空值拒绝；required:true 拒绝跳过；必填选择题有合法 selected 即满足回答，不要求补充文字。全部问题仍需有匹配 ID 的记录（正常回答或明确跳过），避免漏题被误认为答案完整。未打开对话中的 pending 持续保存，切换会话、重建服务或新增询问不能删除它们。

## 自定义备选验收口径

自定义链路要求真实脚本提交 → 原文弹窗 → 用户/隔离验收操作选择或输入 → 自定义接口提交匹配 ACK → Python 按原 ID 回读答案 → 同一自定义工作流继续。单独 UI 演示、人工手写输出、进度协议 ACK 或发送新会话消息不能作为问答回传成功证据；即使该自定义链路全部通过，也不能宣称原生待决请求已被回答。
