"""author:dengwei; date:2026-10-12 16:45:32; desc:探测看板运行标识，按对话隔离事件、确认ACK并保留可恢复拒收记录。"""
import argparse
import contextlib
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

MARKER = 'codex-board-sync/v1'
BASE = 'http://127.0.0.1:8766'

def board_directory():
    return Path(os.environ.get('APPDATA', '')) / 'Codex 协作看板'

def request(path, payload=None, token=None, timeout=2):
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    if token: headers['Authorization'] = 'Bearer ' + token
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=headers), timeout=timeout) as response:
        return json.load(response)

def probe(directory=None):
    directory = directory or board_directory()
    marker_file = directory / 'board-sync-active.json'
    try:
        if marker_file.exists():
            marker = json.loads(marker_file.read_text(encoding='utf-8-sig'))
            expires = datetime.datetime.fromisoformat(marker['expiresAt'].replace('Z','+00:00')).timestamp()
            if marker.get('marker') != MARKER or marker.get('app') != 'codex-collab-board' or marker.get('version') != 1:
                return {'active':False, 'reason':'invalid_marker'}
            if not marker.get('enabled') or expires <= time.time():
                return {'active':False, 'reason':'closed_or_expired'}
            live = request('/api/sync-status')
            active = live.get('version') == 1 and live.get('app') == 'codex-collab-board' and live.get('enabled') is True and live.get('marker') == MARKER and live.get('instanceId') == marker.get('instanceId')
            return {'active':active, 'reason':'live_marker' if active else 'instance_mismatch', 'marker':MARKER}
        # 升级过渡：旧版未发布租约，只在真实快照确认应用身份时接入。
        snapshot = request('/api/snapshot')
        active = snapshot.get('app') == 'codex-collab-board'
        return {'active':active, 'reason':'legacy_live_app' if active else 'app_unavailable', 'marker':MARKER}
    except (OSError,ValueError,KeyError,TypeError):
        return {'active':False, 'reason':'app_unavailable'}

def atomic_json(file, value):
    temporary = file.with_name(file.name + '.' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    os.replace(temporary,file)

def enqueue(event, directory=None):
    directory = directory or board_directory()
    thread = event.get('threadId','')
    if not re.fullmatch(r'[a-zA-Z0-9-]{1,80}',thread): raise ValueError('threadId 无效')
    folder = directory / 'progress-outbox' / thread
    folder.mkdir(parents=True,exist_ok=True)
    atomic_json(folder / (uuid.uuid4().hex + '.json'),event)
    return folder

def reject(file, directory, reason):
    folder = directory / 'progress-rejected'
    folder.mkdir(exist_ok=True)
    target = folder / (uuid.uuid4().hex + '.json')
    # 保留原始事件以供核对，不打印可能包含敏感数据的请求或服务端正文。
    os.replace(file,target)
    atomic_json(target.with_suffix('.reason.json'),{'reason':reason,'time':datetime.datetime.now().astimezone().isoformat()})

def flush(thread, directory=None, token=None):
    directory = directory or board_directory()
    outbox = directory / 'progress-outbox'
    folder = outbox / thread
    folder.mkdir(parents=True,exist_ok=True)
    result = {'accepted':0,'rejected':0,'deferred':0,'pending':0,'reason':'acknowledged'}
    lock = folder / 'send.lock'
    try:
        descriptor = os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    except FileExistsError:
        # 客户端发送最多6秒；异常退出的旧锁一分钟后可恢复。
        if time.time() - lock.stat().st_mtime > 60:
            with contextlib.suppress(FileNotFoundError): lock.unlink()
            return flush(thread,directory,token)
        return {**result,'reason':'sender_busy'}
    try:
        if token is None:
            connection = json.loads((directory / 'progress-connection.json').read_text(encoding='utf-8-sig'))
            if connection.get('endpoint') != BASE + '/api/progress': raise ValueError('invalid_endpoint')
            token = connection['token']
        # 兼容旧版扁平队列，只选择本对话，绝不代发其他任务。
        candidates = []
        for file in [*folder.glob('*.json'),*outbox.glob('*.json')]:
            try:
                event = json.loads(file.read_text(encoding='utf-8-sig'))
                if event.get('threadId') == thread: candidates.append((file,event))
            except (OSError,ValueError,AttributeError):
                if file.parent == folder: reject(file,directory,'malformed_json'); result['rejected'] += 1
        candidates.sort(key=lambda pair:pair[0].stat().st_mtime)
        deadline = time.monotonic() + 6
        for file,event in candidates[:20]:
            remaining = deadline-time.monotonic()
            if remaining <= 0: result['reason']='batch_time_limit'; break
            try:
                ack = request('/api/progress',event,token,timeout=min(2,remaining))
                if ack.get('accepted') is not True or ack.get('eventId') != event.get('eventId'):
                    result['reason']='invalid_ack'; break
                file.unlink(); result['accepted'] += 1
            except urllib.error.HTTPError as error:
                if error.code in [400,413]:
                    try: detail = json.load(error)
                    except (ValueError,OSError): detail = {}
                    retryable = detail.get('retryable') is True or detail.get('code') in ['parent_unavailable','thread_unavailable']
                    # 旧版未提供错误码，缺少父节点/刚创建会话仍留待后续发送。
                    message = detail.get('error','')
                    if not detail.get('code') and ('必须先上报父智能体' in message and event.get('parentAgentId') != event.get('agentId') or 'threadId 必须' in message): retryable=True
                    if retryable: result['deferred'] += 1; continue
                    reject(file,directory,detail.get('code') or 'http_'+str(error.code)); result['rejected'] += 1
                    continue
                result['reason']='http_'+str(error.code); break
            except (OSError,ValueError): result['reason']='transport_unavailable'; break
        result['pending'] = sum(file.exists() for file,_ in candidates)
        return result
    finally:
        os.close(descriptor)
        with contextlib.suppress(FileNotFoundError): lock.unlink()

def sync_plan(folder, state, event_type='progress'):
    if event_type not in ['progress', 'started', 'completed', 'blocked', 'failed']:
        raise ValueError('台账同步事件必须为 progress、started、completed、blocked 或 failed')
    directory = board_directory()
    status = probe(directory)
    if not status['active']:
        return {'status':'inactive','activation':status,'plan':'local_only','events':None,'message':'本地台账已保存；看板未开启，暂不发送'}
    event = {'version':1,'eventId':str(uuid.uuid4()),'threadId':state['threadId'],'agentId':state['threadId'],'type':event_type,'message':state['current']['summary'][:1800]}
    enqueue(event,directory)
    plan = 'pending'
    try:
        connection = json.loads((directory / 'progress-connection.json').read_text(encoding='utf-8-sig'))
        if connection.get('endpoint') != BASE + '/api/progress': raise ValueError('invalid_endpoint')
        registration = request('/api/plans',{'threadId':state['threadId'],'file':str(folder/'state.json')},connection['token'])
        if registration.get('accepted') is True: plan='registered'
        events = flush(state['threadId'],directory,connection['token'])
        complete = plan=='registered' and events['reason']=='acknowledged' and events['pending']==0 and events['rejected']==0
        return {'status':'synced' if complete else 'partial','activation':status,'plan':plan,'events':events,'message':'台账和本对话进度已同步' if complete else '本地台账已保存；同步未全部确认，见 sync 详情'}
    except urllib.error.HTTPError as error:
        return {'status':'pending','activation':status,'plan':plan,'events':None,'errorCode':'http_'+str(error.code),'message':'本地台账已保存；台账注册未确认，下次同步重试'}
    except (OSError,ValueError,KeyError):
        return {'status':'pending','activation':status,'plan':plan,'events':None,'message':'本地台账已保存；台账注册未确认，下次同步重试'}

def main():
    parser = argparse.ArgumentParser(description='Codex看板数据同步公共入口')
    parser.add_argument('command',choices=['probe','report','flush'])
    parser.add_argument('--thread')
    args = parser.parse_args()
    if args.command=='probe': return probe()
    if args.command=='flush':
        if not args.thread or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}',args.thread): raise ValueError('threadId 无效')
        return flush(args.thread) if probe()['active'] else {'reason':'inactive'}
    event = json.load(sys.stdin)
    event.setdefault('version',1); event.setdefault('eventId',str(uuid.uuid4())); event.setdefault('agentId',event['threadId'])
    if event['agentId'] != event['threadId']: event.setdefault('parentAgentId',event['threadId'])
    if event.get('parentAgentId') == event['agentId']: raise ValueError('父节点不能自引用')
    status = probe()
    if not status['active']: return {'activation':status,'reason':'inactive','message':'看板未开启，暂不发送'}
    enqueue(event)
    return {'activation':status,'events':flush(event['threadId'])}

if __name__=='__main__':
    try: print(json.dumps(main(),ensure_ascii=False))
    except (OSError,ValueError,KeyError): raise SystemExit('同步操作未完成，请核对事件结构或本地连接配置；未输出凭据')
