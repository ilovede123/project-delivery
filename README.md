# Project Delivery 项目开发与交付

`project-delivery` 是面向 Codex 的项目交付技能，适用于新建项目、功能迭代、缺陷修复、重构和迁移。它帮助梳理交付范围、选择设计与实施路径、记录验收证据，并在后续对话中恢复未完成的工作。

## 安装

在 Codex 中发送「从 `https://github.com/ilovede123/project-delivery` 安装 `project-delivery` 技能」。安装后，从下一轮对话开始使用 `$project-delivery`。

也可以用 PowerShell 安装到 Codex 的技能目录：

```powershell
$codexFolder = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skillFolder = Join-Path $codexFolder 'skills/project-delivery'
git clone https://github.com/ilovede123/project-delivery.git $skillFolder
```

## 使用示例

- `$project-delivery 按附图实现课程管理页，沿用现有组件并验证筛选、分页和编辑。`
- `$project-delivery 这是报名流程原型，先做可查看的视觉设计，再按确认的方案开发。`
- `$project-delivery 继续上次的迁移任务，从台账恢复验收范围并核对未完成项。`

已有最终 UI 稿时，按稿实现并核对关键状态。只有文字需求或原型时，先产出可查看的视觉设计。后端与缺陷修复按实际范围安排验证。使用台账和同步脚本时需要 Python 3。

## 协作看板

[Codex 协作看板](https://github.com/ilovede123/codex-collab-board) 可按需接收进度。看板关闭时，技能仍维护本地台账，后续可以从检查点继续。

技能入口见 [SKILL.md](SKILL.md)，台账操作和同步条件见 [台账使用](references/ledger.md) 与 [同步开关与激活](references/sync-activation.md)。
