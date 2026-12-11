"""author:dengwei; date:2026-10-12 17:40:59; desc:复用本机租约与凭据，保留必填规则和明确跳过标记，等待真实回答及恢复超时请求。"""
import argparse
import json
import math
import re
import sys
import time
import urllib.error
import uuid
from pathlib import Path

import sync_client


def text(value, label, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(label + '必须为有效文本')
    return value


def normalize_questions(document):
    """将原 request_user_input 及异步单问题输入转换为 UI 展示合同，不改写问题原文。"""
    if not isinstance(document, dict):
        raise ValueError('问题文件必须为 JSON 对象')
    questions = document.get('questions', [document])
    if not isinstance(questions, list) or not questions:
        raise ValueError('questions 必须为非空数组')
    result = []
    for index, question in enumerate(questions):
        if not isinstance(question, dict):
            raise ValueError('问题必须为对象')
        question_id = text(question.get('id', 'question-' + str(index + 1)), '问题 ID')
        title = question.get('title') or question.get('header') or '需要你确认'
        body = question.get('question') or question.get('prompt') or question.get('title')
        item = {'id': question_id, 'title': text(title, '标题'), 'question': text(body, '问题')}
        if 'required' in question:
            if not isinstance(question['required'], bool):
                raise ValueError('required 必须为布尔值')
            item['required'] = question['required']
        options = question.get('options')
        if options is not None:
            if not isinstance(options, list):
                raise ValueError('选项必须为数组')
            normalized = []
            for option in options:
                if isinstance(option, str):
                    option = {'label': option, 'description': ''}
                if not isinstance(option, dict):
                    raise ValueError('选项必须为文本或对象')
                normalized.append({'label': text(option.get('label'), '选项'), 'description': text(option.get('description', ''), '选项说明', True)})
            if len({option['label'] for option in normalized}) != len(normalized):
                raise ValueError('选项名称不能重复')
            if normalized:
                item['options'] = normalized
        result.append(item)
    if len({item['id'] for item in result}) != len(result):
        raise ValueError('问题 ID 不能重复')
    return result


def connection():
    directory = sync_client.board_directory()
    if not sync_client.probe(directory).get('active'):
        raise ValueError('看板当前未开启或租约无效')
    config = json.loads((directory / 'progress-connection.json').read_text(encoding='utf-8-sig'))
    if config.get('endpoint') != sync_client.BASE + '/api/progress':
        raise ValueError('连接配置必须指向本机看板')
    return text(config.get('token'), '本机连接凭据')


def valid_id(value):
    # UUID 也是恢复索引，限制路径段格式，避免未知 URL 或路径注入。
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise ValueError('问答 ID 必须为 UUID') from None
    return str(parsed)


def validate_answers(answers, expected=None):
    if not isinstance(answers, list) or not answers:
        raise ValueError('回答合同无效')
    result = []
    for answer in answers:
        if not isinstance(answer, dict):
            raise ValueError('回答合同无效')
        item = {'id': text(answer.get('id'), '回答 ID'), 'answer': text(answer.get('answer'), '回答', True)}
        if answer.get('selected') is not None:
            item['selected'] = text(answer['selected'], '所选选项')
        if 'skipped' in answer:
            if not isinstance(answer['skipped'], bool):
                raise ValueError('skipped 必须为布尔值')
            item['skipped'] = answer['skipped']
        question = expected.get(item['id'], {}) if isinstance(expected, dict) else {}
        if item.get('skipped') is True:
            if question.get('required') is True or item['answer'].strip() or 'selected' in item:
                raise ValueError('必填问题不能跳过，跳过不能包含答案')
        elif not item['answer'].strip() and 'selected' not in item:
            raise ValueError('空回答需要明确 skipped')
        if 'selected' in item and question and not any(option['label'] == item['selected'] for option in question.get('options', [])):
            raise ValueError('回答选项无效')
        result.append(item)
    ids = [item['id'] for item in result]
    if len(set(ids)) != len(ids) or (expected is not None and set(ids) != set(expected)):
        raise ValueError('回答与问题不对应')
    return result


def wait_for_answer(decision_id, token, timeout=300, expected=None):
    decision_id = valid_id(decision_id)
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError('等待时间不能为负数')
    deadline = time.monotonic() + timeout
    while True:
        try:
            response = sync_client.request('/api/decisions/' + decision_id, token=token, timeout=2)
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return {'status': 'error', 'id': decision_id, 'reason': 'http_' + str(error.code), 'resume': 'resume --id ' + decision_id}
            response = {'status': 'pending'}
        except OSError:
            # 临时断线不丢失已提交问题；到期仍返回原 ID，后续可以显式恢复。
            response = {'status': 'pending'}
        if not isinstance(response, dict):
            raise ValueError('问答状态合同无效')
        if response.get('status') == 'answered':
            questions = expected
            if questions is None and isinstance(response.get('questions'), list):
                questions = {question['id']: question for question in response['questions']}
            return {'status': 'answered', 'id': decision_id, 'answers': validate_answers(response.get('answers'), questions)}
        if response.get('status') != 'pending':
            raise ValueError('问答状态合同无效')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {'status': 'pending', 'id': decision_id, 'reason': 'timeout', 'resume': 'resume --id ' + decision_id}
        time.sleep(min(1, remaining))


def submit(thread_id, document, token):
    if not re.fullmatch(r'[a-zA-Z0-9-]{1,80}', thread_id):
        raise ValueError('threadId 无效')
    questions = normalize_questions(document)
    decision_id = str(uuid.uuid4())
    payload = {'version': 1, 'id': decision_id, 'threadId': thread_id,
               'context': text(document.get('context', '当前任务 · 等待决策'), '上下文'), 'questions': questions}
    response = sync_client.request('/api/decisions', payload, token=token, timeout=2)
    if not isinstance(response, dict) or response.get('accepted') is not True or response.get('id') != decision_id:
        raise ValueError('问题提交未收到匹配 ACK')
    return decision_id, {question['id']: question for question in questions}


def parser():
    result = argparse.ArgumentParser(description='本机看板自定义问答桥接，不代替原生 pending-tool 回答')
    commands = result.add_subparsers(dest='command', required=True)
    for command_name in ['ask', 'start']:
        command = commands.add_parser(command_name)
        command.add_argument('--thread', required=True)
        command.add_argument('--file', required=True)
        if command_name == 'ask':
            command.add_argument('--timeout', type=float, default=300)
    command = commands.add_parser('resume')
    command.add_argument('--id', required=True)
    command.add_argument('--timeout', type=float, default=300)
    return result


def run(args):
    if not math.isfinite(getattr(args, 'timeout', 0)) or getattr(args, 'timeout', 0) < 0:
        raise ValueError('等待时间不能为负数')
    if args.command == 'resume':
        decision_id = valid_id(args.id)
        return wait_for_answer(decision_id, connection(), args.timeout)
    document = json.loads(Path(args.file).read_text(encoding='utf-8-sig'))
    normalize_questions(document)
    token = connection()
    decision_id, expected = submit(args.thread, document, token)
    if args.command == 'start':
        return {'status': 'pending', 'id': decision_id, 'resume': 'resume --id ' + decision_id}
    return wait_for_answer(decision_id, token, args.timeout, expected)


if __name__ == '__main__':
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError) as error:
        # 不打印异常正文、请求数据或连接配置，避免泄露凭据和用户输入。
        reason = 'http_' + str(error.code) if isinstance(error, urllib.error.HTTPError) else 'decision_unavailable'
        print(json.dumps({'status': 'error', 'reason': reason, 'message': '问答未完成，请核对问题文件、本机看板连接和接口状态'}, ensure_ascii=False))
        sys.exit(1)
