"""Regression tests for structured/model-text drafting recovery; no Ollama required."""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.filetools import config as paths
from app.unified import database, service


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'WORKSPACES', tmp_path / 'workspaces')
    monkeypatch.setattr(paths, 'BACKUP_ROOT', tmp_path / 'backups')
    monkeypatch.setattr(database, 'DB', tmp_path / 'data' / 'unified.sqlite')
    monkeypatch.setattr(database, 'ROOT', tmp_path)
    monkeypatch.setattr(service, '_ACTIVE', None)
    service.create_project('DraftDemo')
    conv = service.new_conversation('DraftDemo')
    run = {
        'id': uuid.uuid4().hex,
        'conversation_id': conv['id'],
        'project': 'DraftDemo',
        'instruction': 'Make a Python calculator',
        'action': 'build',
        'status': 'running',
        'stage': 'generating',
        'files': [{'path': 'app.py', 'purpose': 'main app', 'operation': 'create',
                   'before_sha': None, 'bytes': 0, 'applied': False}],
        'folders': [],
        'drafts': {},
        'events': [],
        'attachments': '',
    }
    database.save_run(run)
    return tmp_path / 'workspaces' / 'DraftDemo', run


def test_extract_embedded_python_block_and_preserve_markdown():
    text = 'Here is your file:\n```python\nprint(1 + 2)\n```\nYou can run it.'
    assert service._strip_fence(text, path='app.py') == 'print(1 + 2)\n'
    readme = '## Example\n\n```python\nprint(1 + 2)\n```'
    assert service._strip_fence(readme, path='README.md') == readme + '\n'


def test_json_content_wrapper_still_accepted():
    assert service._strip_fence('{"content":"print(123)\\n"}', path='app.py') == 'print(123)\n'


@pytest.mark.asyncio
async def test_syntax_feedback_retries_and_recovers(demo, monkeypatch):
    workspace, run = demo
    calls = []
    answers = iter(['Here is app.py:\nprint(1 + 2)', 'def main(:\n    pass', 'print(1 + 2)'])

    async def fake_model(system, prompt, **kwargs):
        calls.append(prompt)
        return next(answers)

    monkeypatch.setattr(service, '_model', fake_model)
    await service._draft(run)
    assert run['drafts']['app.py'] == 'print(1 + 2)\n'
    assert len(calls) == 3
    assert 'invalid' in calls[1].lower() and 'app.py' in calls[1]
    assert 'invalid' in calls[2].lower()
    assert not (workspace / 'app.py').exists()  # Draft first, apply only later.
    assert len([e for e in run['events'] if 'Retrying' in e['text']]) == 2


@pytest.mark.asyncio
async def test_invalid_after_three_attempts_leaves_workspace_untouched(demo, monkeypatch):
    workspace, run = demo
    count = 0

    async def fake_model(*args, **kwargs):
        nonlocal count
        count += 1
        return 'I cannot provide Python code.'

    monkeypatch.setattr(service, '_model', fake_model)
    with pytest.raises(service.UnifiedError, match='after 3 attempts'):
        await service._draft(run)
    assert count == 3
    assert not (workspace / 'app.py').exists()
    assert run['drafts'] == {}


@pytest.mark.asyncio
async def test_fenced_code_is_accepted_without_retry(demo, monkeypatch):
    workspace, run = demo
    calls = 0

    async def fake_model(*args, **kwargs):
        nonlocal calls
        calls += 1
        return 'I wrote the file:\n```python\nprint("ok")\n```\nDone.'

    monkeypatch.setattr(service, '_model', fake_model)
    await service._draft(run)
    assert run['drafts']['app.py'] == 'print("ok")\n'
    assert calls == 1
    assert not (workspace / 'app.py').exists()
