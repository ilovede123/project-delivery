# 本地台账与命令

## 同步状态与批量更新

脚本共享 `scripts/sync_client.py`，在应用开启时发送。返回的 `sync.status` 区分 `synced / partial / pending / inactive`，`sync.plan=registered` 表示台账注册ACK，`sync.events` 记录本对话事件的accepted/rejected/deferred/pending数量。不能仅凭注册成功声称活动事件全部同步。应用未开启时保存本地，不制造待发心跳；下次工作边界重新探测并同步最新状态。

一批关联更新先用 `--offline mark/node` 保存，最后只发一次检查点或sync。`checkpoint --phase comparison|implementation|verification` 明确跨任务阶段；`--stage` 保留中文业务名称。结束或未知阶段不传phase，会清除旧值。实际运行项仍由业务显式mark running，不能因为主线程active把所有工作项记作running。

```powershell
python $ledger --project $project --thread $thread --offline mark --id '<当前项>' --implementation done
python $ledger --project $project --thread $thread --offline mark --id '<下一项>' --implementation running
python $ledger --project $project --thread $thread checkpoint --node '<下一项>' --phase implementation --stage '实现' --summary '<已核实结果与当前工作>' --next '<具体下一步>'
```

用户明确授权的虚拟演示必须使用独立项目目录，标题、节点和证据全部标注【虚拟演示】；演示的passed只表示模拟状态。普通项目禁止把模拟数据、进度动画或静态检查冒充真实验收。演示结束保存实际时间线与ACK结果，不将虚拟状态合并至真实台账。

`scripts/ledger.py` 仅使用 Python 标准库。所有命令先提供 `--project <真实根目录> --thread <主对话UUID>`，可加 `--offline` 仅保存本地；默认尝试注册看板台账并发送一次真实摘要。看板暂不可用不会使已经完成的本地写入丢失，后续 `sync` 重试。

目录为 `.codex-board/<threadId>/`：

- `state.json`：项目配对、模块/页面/按钮索引、阶段状态及证据引用。
- `CURRENT.md`：自动生成的短检查点，用于上下文压缩后恢复。
- `history.jsonl`：范围与进度操作历史，按需查询。
- `ledger.lock`：并发写入锁。禁止手工同时覆盖 state.json。

证据文档沿用项目已有审查目录，例如 `migration-audit/<pair>/<module>/<action>.md`。台账只登记路径和摘要，不复制整份证据进上下文。

```powershell
$ledger = '<本技能实际目录>/scripts/ledger.py'
$project = '<真实项目根目录>'
$thread = '<主对话 UUID>'
python $ledger --project $project --thread $thread init --title '跨项目迁移' --kind migration --reason '源项目功能向目标项目迁移' 
python $ledger --project $project --thread $thread pair --id P01 --name '实际源项目 → 实际目标项目' --source '<真实源目录>' --target '<真实目标目录>'
python $ledger --project $project --thread $thread node --id P01.course --pair P01 --level module --title '课程管理'
python $ledger --project $project --thread $thread node --id P01.course.manage --pair P01 --level page --parent P01.course --title '课程列表' --route '/course/manage'
python $ledger --project $project --thread $thread node --id P01.course.manage.delete --pair P01 --level action --parent P01.course.manage --title '删除课程' --control '删除按钮' --owner '<稳定 agentId>'
python $ledger --project $project --thread $thread checkpoint --summary '正在核验删除动作的真实写入与权限边界' --stage '功能验证' --node P01.course.manage.delete --next '验证刷新回显及失败回滚'
python $ledger --project $project --thread $thread mark --id P01.course.manage.delete --comparison done --implementation done --verification blocked --notes '静态与定向测试通过，浏览器及持久化验证尚未完成'
# 只有实际业务验收通过且证据文件已保存后：
python $ledger --project $project --thread $thread mark --id P01.course.manage.delete --verification passed --evidence 'migration-audit/P01/course/delete.md'
# 每组控件清单确实盘点完成后，用同一 pair 命令加 --inventory-complete。
# 所有预期项目对完成盘点才执行：
python $ledger --project $project --thread $thread freeze
python $ledger --project $project --thread $thread sync
# 用户确认迁移范围变更时：
python $ledger --project $project --thread $thread scope --expected-pairs 8 --reason '新增第八组迁移，范围已确认，重新盘点分母'
```

例子不是当前项目的实际结果，不可照抄 passed 状态。脚本不会自动认定测试证据真实有效，主智能体必须核验语义。

增加节点或项目对会解除范围冻结；已冻结后的新增项会递增范围版本。`pair` 命令不允许悄悄替换既有源/目标。台账不提供删除失败项的快捷命令。需要范围排除时先形成决策证据并明确用户授权，再作为范围变更处理。

前端可按项目对过滤并通过 parentId 下钻：模块 → 页面 → 按钮。API 快照包含 task.plan 和 task.planProgress；没有冻结分母时 totalPercent 为 null。Codex 原生对话摘要在 task.summary；台账 current.summary 为业务进展摘要，二者不能混淆。

看板默认读取原生会话 cwd 下 `.codex-board/<thread>/state.json`；工作项目与会话 cwd 不同时，脚本使用带凭据的 `POST /api/plans` 显式登记，且路径必须是这个约定结构。台账单文件最大 10 MiB / 20000 节点，超过后按任务分区并维护索引，不把全项目每一行源代码纳入台账。

## 通用任务示例

```powershell
python $ledger --project $project --thread $thread init --title '通用看板开发' --kind feature --reason '交付 Electron 应用功能'
python $ledger --project $project --thread $thread group --id board --name '看板应用'
python $ledger --project $project --thread $thread node --id board.progress --pair board --level phase --title '进度体系'
python $ledger --project $project --thread $thread node --id board.progress.persistence --pair board --parent board.progress --level work_item --title '上下文压缩后恢复台账'
python $ledger --project $project --thread $thread classify --kind feature --reason '用户确认主要交付为功能开发'
```

通用任务的三类登记维度（comparison/implementation/verification）分别表示范围或问题确认、实际执行或交付、结果验收；看板随 kind 显示对应的阶段名称。旧合同字段 pairs/expectedPairs 在非迁移类型中表示工作分组/预期分组数，仅为 v1 数据兼容；非迁移无需源目标目录。范围未冻结时 totalPercent 为 null；界面可按已登记数量显示带“盘点中”标记的局部覆盖率，不称为最终全局百分比。

## 已结束对话继续开发

```powershell
# 只重开实际受影响项；phase 对应本轮真实阶段，stage 可按业务类型覆盖。
python $ledger --project $project --thread $thread resume --id board.progress.persistence --phase implementation --stage 实现 --summary '继续修正断点恢复' --next '集中验证恢复链路' --reason '用户追加恢复行为要求'
# 仅复验时使用 verification，保留实施结果：
python $ledger --project $project --thread $thread resume --id board.progress.persistence --phase verification --summary '重读恢复证据并回归' --next '登记实际结果' --reason '用户要求重新验收'
```

resume 仅接收已登记叶子项，保存续作审计记录，保留旧证据、其它项和冻结范围，主动同步 started。新增需求先增量登记新项并明确当前 phase，盘点完成后 freeze；禁止重新 init 或全部状态清零。纯聊天不执行 resume。

## 本轮收尾

普通 checkpoint 保存进展，不通知完成。先 mark 本轮全部承诺叶子并提供实际证据，然后：

```powershell
python scripts/ledger.py --project '<项目>' --thread '<主对话 UUID>' finish --node '<本轮叶子一>' --node '<本轮叶子二>' --outcome completed --summary '本轮交付与验证结果；历史未完项另列' --next '等待用户新任务或后续事项'
```

遇到实际阻塞/失败使用 blocked/failed，next 必须写恢复条件。finish 不代替 mark、不改验收、不造 100%，清 phase 并发送真实终态。检查 sync 的 plan、events ACK；未确认可以有界 sync 重试，sync 复用持久化终态，不改回 progress。resume 清除旧终态并发送 started。不得在 finish 之后又发送 progress 冒充仍在运行。

收尾门禁：必须先查看整份台账的未验收清单，有可执行项继续实施或验收；完成所选叶子不允许忽略其它未验收项。finish completed 会拒绝整范围任何未验收项及未冻结范围。真实外部阻塞先记录证据和恢复条件，使用 finish blocked 列明已完成与受阻项，不将项目标成完成；后续依赖恢复时 resume 并闭环原验收。
