"""author:dengwei; date:2026-10-13 09:08:49; desc:持久化任务台账、真实阶段前置校验、续作审计、终态收尾与看板同步。"""
import argparse
import copy
import contextlib
import datetime
import json
import os
import re
import time
import uuid
import urllib.request
from sync_client import sync_plan
from pathlib import Path


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


@contextlib.contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'ledger.lock').open('a+b') as stream:
        if not stream.tell():
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            deadline = time.monotonic() + 5
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1); break
                except OSError:
                    if time.monotonic() > deadline:
                        raise ValueError('台账正在由另一智能体更新，请稍后重试')
                    time.sleep(0.1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def totals(state):
    actions = [node for node in state['nodes'] if node['level'] in ['action', 'work_item']]
    verified = sum(node['verification'] == 'passed' for node in actions)
    return {'pairs': len(state['pairs']), 'expectedPairs': state['expectedPairs'], 'discovered': len(actions),
            'compared': sum(node['comparison'] == 'done' for node in actions),
            'implemented': sum(node['implementation'] in ['done', 'not_required'] for node in actions),
            'verified': verified, 'totalPercent': verified * 100 // len(actions) if state['baseline']['frozen'] and actions else None}


def invalidate_scope(state):
    if state['baseline']['frozen']:
        state['baseline']['version'] += 1
    state['baseline']['frozen'] = False


def save(folder, state, operation):
    state['current']['updatedAt'] = now()
    temporary = folder / ('state-' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, folder / 'state.json')
    count = totals(state)
    active = next((node for node in state['nodes'] if node['id'] == state['current'].get('nodeId')), None)
    progress = f"{count['totalPercent']}% 功能验收覆盖率" if count['totalPercent'] is not None else '总进度待确定（范围尚未冻结）'
    text = f"# {state['title']}\n\n会话：{state['threadId']}\n更新时间：{state['current']['updatedAt']}\n范围版本：{state['baseline']['version']}\n\n"
    text += f"当前摘要：{state['current']['summary']}\n当前阶段：{state['current']['stage']}\n工作项：{state['current'].get('nodeId') or '尚未领取'}\n下一步：{state['current']['next']}\n\n"
    text += f"项目对 {count['pairs']}/{count['expectedPairs']}；已发现 {count['discovered']} 个动作；已对比 {count['compared']}；已实施/无需变更 {count['implemented']}；已验收 {count['verified']}。\n{progress}\n"
    if active:
        text += f"\n当前功能：{active['title']}\n所属项目对：{active['pairId']}\n页面/控件：{active.get('route','')} / {active.get('control','')}\n负责人：{active.get('owner','未登记')}\n阻塞/备注：{active.get('notes','')}\n证据：{'；'.join(active['evidence']) or '尚未验证'}\n"
    text += '\n恢复时先读取本文件与 state.json 的当前工作项，再按证据路径复核。详细历史见 history.jsonl，不需要全部加入上下文。\n'
    temporary = folder / ('current-' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(text, encoding='utf-8'); os.replace(temporary, folder / 'CURRENT.md')
    with (folder / 'history.jsonl').open('a', encoding='utf-8') as history:
        history.write(json.dumps({'time': now(), 'operation': operation, 'current': state['current'], 'totals': count}, ensure_ascii=False) + '\n')


def sync(folder, state, event_type='progress'):
    return sync_plan(folder, state, event_type=event_type)


def run(args):
    if not re.fullmatch(r'[a-zA-Z0-9-]{1,80}', args.thread):
        raise ValueError('会话 UUID 无效')
    project = Path(args.project).resolve()
    if not project.is_dir():
        raise ValueError('项目根目录不存在')
    folder = project / '.codex-board' / args.thread
    with locked(folder):
        if args.command == 'init':
            if (folder / 'state.json').exists():
                raise ValueError('台账已存在，请读取后续接，禁止覆盖重建')
            if args.expected_pairs < 1:
                raise ValueError('预期项目对必须大于零')
            state = {'version': 1, 'threadId': args.thread, 'title': args.title, 'expectedPairs': args.expected_pairs,
                     'kind': args.kind, 'classificationReason': args.reason,
                     'baseline': {'version': 1, 'frozen': False}, 'current': {'summary': '范围盘点尚未完成', 'stage': '盘点范围', 'next': '核实项目配对和功能动作清单', 'updatedAt': now()}, 'pairs': [], 'nodes': []}
        else:
            state = json.loads((folder / 'state.json').read_text(encoding='utf-8'))
        if args.command == 'pair':
            source, target = Path(args.source).resolve(), Path(args.target).resolve()
            if not source.is_dir() or not target.is_dir() or source == target:
                raise ValueError('必须提供两个真实且不同的项目路径')
            pair = next((item for item in state['pairs'] if item['id'] == args.id), None)
            if pair:
                if pair['source'] != str(source) or pair['target'] != str(target):
                    raise ValueError('既有配对不能悄悄替换源/目标，请登记范围变更')
                if pair['inventoryComplete'] and not args.inventory_complete:
                    invalidate_scope(state)
                pair['inventoryComplete'] = args.inventory_complete
            else:
                invalidate_scope(state)
                state['pairs'].append({'id': args.id, 'name': args.name, 'source': str(source), 'target': str(target), 'inventoryComplete': args.inventory_complete})
        elif args.command == 'group':
            if state.get('kind') == 'migration':
                raise ValueError('迁移任务使用 pair 登记真实源/目标，不能用通用分组代替')
            group = next((item for item in state['pairs'] if item['id'] == args.id), None)
            if group:
                if group['inventoryComplete'] and not args.inventory_complete:
                    invalidate_scope(state)
                group['inventoryComplete'] = args.inventory_complete
            else:
                invalidate_scope(state)
                state['pairs'].append({'id': args.id, 'name': args.name, 'path': str(project), 'inventoryComplete': args.inventory_complete})
        elif args.command == 'classify':
            state['kind'] = args.kind
            state['classificationReason'] = args.reason
        elif args.command == 'node':
            if any(item['id'] == args.id for item in state['nodes']):
                raise ValueError('工作项 ID 已存在，使用 mark 更新')
            pair = next((item for item in state['pairs'] if item['id'] == args.pair), None)
            if not pair:
                raise ValueError('必须先登记项目对')
            parent = next((item for item in state['nodes'] if item['id'] == args.parent), None)
            required = {'page': 'module', 'action': 'page'}
            if args.level in required and (not parent or parent['level'] != required[args.level] or parent['pairId'] != args.pair):
                raise ValueError('层级必须为模块 → 页面 → 按钮')
            if args.level == 'module' and args.parent:
                raise ValueError('模块没有工作项父节点')
            if args.level in ['phase', 'work_item'] and args.parent and (not parent or parent['level'] != 'phase' or parent['pairId'] != args.pair):
                raise ValueError('通用工作项应挂在相同分组的阶段下')
            invalidate_scope(state); pair['inventoryComplete'] = False
            state['nodes'].append({'id': args.id, 'parentId': args.parent, 'pairId': args.pair, 'level': args.level, 'title': args.title, 'route': args.route, 'control': args.control, 'owner': args.owner, 'comparison': 'pending', 'implementation': 'pending', 'verification': 'pending', 'evidence': [], 'notes': ''})
        elif args.command == 'mark':
            node = next((item for item in state['nodes'] if item['id'] == args.id), None)
            if not node or node['level'] not in ['action', 'work_item']:
                raise ValueError('进度登记必须指向真实按钮/业务动作工作项')
            for dimension in ['comparison', 'implementation', 'verification']:
                value = getattr(args, dimension)
                if value:
                    node[dimension] = value
            if args.evidence:
                for item in args.evidence:
                    file = Path(item); file = file if file.is_absolute() else project / file
                    if not file.is_file():
                        raise ValueError('验证证据文件不存在：' + item)
                node['evidence'] = list(dict.fromkeys(node['evidence'] + args.evidence))
            if args.notes is not None:
                node['notes'] = args.notes
            if node['verification'] == 'passed' and (not node['evidence'] or node['comparison'] != 'done' or node['implementation'] not in ['done', 'not_required']):
                raise ValueError('验收通过必须已对比、已实施/无需变更并提供实际验收证据')
        elif args.command == 'resume':
            # 续作只重开指定叶子项；保留旧证据与冻结范围，不能重建整份台账。
            node = next((item for item in state['nodes'] if item['id'] == args.id), None)
            if not node or node['level'] not in ['action', 'work_item']:
                raise ValueError('续作必须指向已登记的按钮/业务动作工作项')
            stage = args.stage or {'comparison': '需求明确', 'implementation': '实现', 'verification': '验收'}[args.phase]
            if any(not value.strip() or len(value) > 1800 for value in [args.summary, stage, args.next, args.reason]):
                raise ValueError('续作摘要、阶段、下一步和原因必须非空且各不超过 1800 字符')
            if args.phase == 'verification' and (node['comparison'] != 'done' or node['implementation'] not in ['done', 'not_required']):
                raise ValueError('重新验收前必须已明确需求且已实施/无需变更')
            if args.phase == 'implementation' and node['comparison'] != 'done':
                raise ValueError('重新实施前必须已明确需求，先续作 comparison 并登记实际确认结果')
            previous = copy.deepcopy(node)
            previous.pop('resumeHistory', None)
            audit = {'time': now(), 'reason': args.reason, 'phase': args.phase,
                     'previousNode': previous, 'previousCurrent': copy.deepcopy(state['current']),
                     'baseline': copy.deepcopy(state['baseline'])}
            node[args.phase] = 'running'
            if args.phase == 'comparison':
                node['implementation'] = 'pending'
            if args.phase in ['comparison', 'implementation']:
                node['verification'] = 'pending'
            state['current'].update({'summary': args.summary, 'stage': stage, 'next': args.next,
                                     'phase': args.phase, 'nodeId': node['id']})
            for field in ['outcome', 'finishedAt', 'nodeIds']:
                state['current'].pop(field, None)
            audit['resumedStatus'] = {dimension: node[dimension] for dimension in ['comparison', 'implementation', 'verification']}
            node.setdefault('resumeHistory', []).append(audit)
        elif args.command == 'finish':
            if any(not value.strip() or len(value) > 1800 for value in [args.summary, args.next]):
                raise ValueError('收尾摘要和下一步必须非空且各不超过 1800 字符')
            stage = args.stage or {'completed': '本轮已完成', 'blocked': '本轮阻塞', 'failed': '本轮失败'}[args.outcome]
            if not stage.strip() or len(stage) > 1800:
                raise ValueError('收尾阶段必须非空且不超过 1800 字符')
            ids = list(dict.fromkeys(args.node))
            nodes = [next((node for node in state['nodes'] if node['id'] == node_id), None) for node_id in ids]
            if any(not node or node['level'] not in ['action', 'work_item'] for node in nodes):
                raise ValueError('收尾必须指定本轮真实叶子工作项')
            if args.outcome == 'completed' and any(node['comparison'] != 'done' or node['implementation'] not in ['done', 'not_required'] or node['verification'] != 'passed' or not node['evidence'] for node in nodes):
                raise ValueError('本轮完成必须所有指定工作项已验证并有证据；未验收或阻塞不能报 completed')
            unfinished = [node for node in state['nodes'] if node['level'] in ['action', 'work_item'] and node['verification'] != 'passed']
            if args.outcome == 'completed' and unfinished:
                if any(node['verification'] != 'blocked' for node in unfinished):
                    raise ValueError('当前范围仍有可执行或待核实的未验收项，必须继续实施/验收，不能仅结束所选工作项')
                raise ValueError('当前范围仍有明确阻塞项，必须报告 blocked 及恢复条件，不能把项目标为 completed')
            if args.outcome == 'completed' and not state['baseline']['frozen']:
                raise ValueError('当前范围尚未盘点冻结，必须先核对完整清单，不能报告项目 completed')
            # 结束的是本轮交付，不篡改历史工作项或冻结分母，不把对话结束冒充全部验收。
            state['current'].pop('phase', None)
            state['current'].update({'summary': args.summary, 'stage': stage, 'next': args.next,
                                     'outcome': args.outcome, 'finishedAt': now(), 'nodeIds': ids, 'nodeId': ids[-1]})
        elif args.command == 'checkpoint':
            if any(len(value) > 1800 for value in [args.summary, args.stage, args.next]):
                raise ValueError('检查点摘要、阶段和下一步各不能超过 1800 字符')
            if args.node and not any(item['id'] == args.node for item in state['nodes']):
                raise ValueError('当前工作项不存在')
            if args.phase:
                # 先校验事实，再写检查点；阶段文字不能代替上一阶段的真实归账。
                node_id = args.node or state['current'].get('nodeId')
                node = next((item for item in state['nodes'] if item['id'] == node_id), None)
                if not node or node['level'] not in ['action', 'work_item']:
                    raise ValueError('明确阶段必须通过 --node 指定或沿用已登记的叶子工作项，不能使用模块/页面容器')
                if state['current'].get('outcome') in ['completed', 'blocked', 'failed']:
                    raise ValueError(f'本轮已有终态，真实新任务必须先 resume --id {node_id} --phase {args.phase} --summary ... --next ... --reason ...；纯聊天不改台账')
                if node[args.phase] in ['done', 'not_required', 'passed']:
                    raise ValueError(f'所选阶段已有完成结果，重开旧项必须先 resume --id {node_id} --phase {args.phase} --summary ... --next ... --reason ...，不能用 checkpoint 覆盖')
                if args.phase in ['implementation', 'verification'] and node['comparison'] != 'done':
                    raise ValueError(f'需求尚未明确；核实真实结果后先 mark --id {node_id} --comparison done，再 checkpoint --phase {args.phase}；禁止自动补完成')
                if args.phase == 'verification' and node['implementation'] not in ['done', 'not_required']:
                    raise ValueError(f'实施尚未完成；核实真实结果后先 mark --id {node_id} --implementation done（无需变更时用 not_required），再 checkpoint --phase verification；禁止自动补完成')
            state['current'].update({'summary': args.summary, 'stage': args.stage, 'next': args.next})
            # 明确传递阶段；未知阶段清除旧值，避免切换后仍显示旧阶段运行。
            if args.phase:
                for field in ['outcome', 'finishedAt', 'nodeIds']:
                    state['current'].pop(field, None)
                state['current']['phase'] = args.phase
            else:
                state['current'].pop('phase', None)
            if args.node:
                state['current']['nodeId'] = args.node
        elif args.command == 'scope':
            if args.expected_pairs < len(state['pairs']):
                raise ValueError('预期配对不能小于已登记数量；不能借范围变更隐藏失败项')
            invalidate_scope(state)
            state['expectedPairs'] = args.expected_pairs
            state['current']['summary'] = '范围变更：' + args.reason
        elif args.command == 'freeze':
            if len(state['pairs']) != state['expectedPairs'] or any(not pair['inventoryComplete'] or not any(node['pairId'] == pair['id'] and node['level'] in ['action', 'work_item'] for node in state['nodes']) for pair in state['pairs']):
                raise ValueError('所有预期配对及按钮清单完成盘点后才能冻结分母')
            state['baseline']['frozen'] = True
        if args.command != 'sync':
            save(folder, state, args.command)
    event_type = 'started' if args.command == 'resume' else args.outcome if args.command == 'finish' else state['current'].get('outcome', 'progress') if args.command == 'sync' else 'progress'
    result = None if args.offline else sync(folder, state, event_type)
    return {'file': str(folder / 'state.json'), 'progress': totals(state), 'message': '仅保存本地台账' if args.offline else result['message'], 'sync': result}


def parser():
    result = argparse.ArgumentParser(description='大型项目可恢复任务台账')
    result.add_argument('--project', required=True); result.add_argument('--thread', required=True)
    result.add_argument('--offline', action='store_true', help='仅本地写入，不访问看板')
    commands = result.add_subparsers(dest='command', required=True)
    kinds = ['migration', 'feature', 'bugfix', 'audit', 'refactor', 'research', 'operations', 'other']
    command = commands.add_parser('init'); command.add_argument('--title', required=True); command.add_argument('--expected-pairs', type=int, default=1)
    command.add_argument('--kind', choices=kinds, default='other'); command.add_argument('--reason', default='尚未识别任务类型')
    command = commands.add_parser('classify'); command.add_argument('--kind', choices=kinds, required=True); command.add_argument('--reason', required=True)
    command = commands.add_parser('group'); command.add_argument('--id', required=True); command.add_argument('--name', required=True); command.add_argument('--inventory-complete', action='store_true')
    command = commands.add_parser('pair')
    for field in ['id', 'name', 'source', 'target']:
        command.add_argument('--' + field, required=True)
    command.add_argument('--inventory-complete', action='store_true')
    command = commands.add_parser('node')
    for field in ['id', 'pair', 'title']:
        command.add_argument('--' + field, required=True)
    command.add_argument('--level', choices=['module', 'page', 'action', 'phase', 'work_item'], required=True)
    for field in ['parent', 'route', 'control', 'owner']:
        command.add_argument('--' + field)
    command = commands.add_parser('mark'); command.add_argument('--id', required=True)
    command.add_argument('--comparison', choices=['pending', 'running', 'done'])
    command.add_argument('--implementation', choices=['pending', 'running', 'done', 'not_required'])
    command.add_argument('--verification', choices=['pending', 'running', 'passed', 'failed', 'blocked'])
    command.add_argument('--evidence', action='append'); command.add_argument('--notes')
    command = commands.add_parser('checkpoint')
    command.add_argument('--phase', choices=['comparison','implementation','verification'])
    for field in ['summary', 'stage', 'next']:
        command.add_argument('--' + field, required=True)
    command.add_argument('--node')
    command = commands.add_parser('resume', help='保留既有范围和历史，重开指定工作项的真实续作')
    command.add_argument('--phase', choices=['comparison', 'implementation', 'verification'], required=True)
    for field in ['id', 'summary', 'next', 'reason']:
        command.add_argument('--' + field, required=True)
    command.add_argument('--stage')
    command = commands.add_parser('finish', help='同步本轮终态及 ACK，不修改验收统计')
    command.add_argument('--node', required=True, action='append')
    command.add_argument('--outcome', choices=['completed', 'blocked', 'failed'], required=True)
    command.add_argument('--summary', required=True); command.add_argument('--next', required=True)
    command.add_argument('--stage')
    commands.add_parser('freeze'); commands.add_parser('sync')
    command = commands.add_parser('scope'); command.add_argument('--expected-pairs', type=int, required=True); command.add_argument('--reason', required=True)
    return result


if __name__ == '__main__':
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False))
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit('台账操作未完成：' + str(error))
