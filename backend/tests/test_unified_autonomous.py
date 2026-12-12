"""Regression tests for unified local autonomous mode (no real Ollama/Docker)."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import re
import time
import uuid
import zipfile
from pathlib import Path

import pytest

from app.filetools import config as paths
from app.unified import database, service


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'WORKSPACES', tmp_path / 'workspaces')
    monkeypatch.setattr(paths, 'BACKUP_ROOT', tmp_path / 'backups')
    monkeypatch.setattr(database, 'DB', tmp_path / 'db' / 'unified.sqlite')
    monkeypatch.setattr(database, 'ROOT', tmp_path)
    service._GRANTS.clear()
    monkeypatch.setattr(service, '_ACTIVE', None)
    project = 'Demo'
    service.create_project(project)
    yield tmp_path, project
    service._GRANTS.clear()


def test_workspace_creation_and_scope(env):
    root, project = env
    assert (root/'workspaces'/project).is_dir()
    assert service.list_projects()['projects'] == ['Demo']
    for name in ('../outside', '.env', 'bad/name', 'CON', 'secret_access'):
        with pytest.raises(service.UnifiedError):
            service.create_project(name)


def test_grant_required_and_expiration(env):
    _, project = env
    with pytest.raises(service.UnifiedError):
        service.require_grant(project, '')
    info = service.grant(project, True)
    service.require_grant(project, info['grant_token'])
    with pytest.raises(service.UnifiedError):
        service.require_grant('Other', info['grant_token'])
    digest = hashlib.sha256(info['grant_token'].encode()).hexdigest()
    service._GRANTS[digest] = (project, time.monotonic()-10)
    with pytest.raises(service.UnifiedError):
        service.require_grant(project, info['grant_token'])


def test_safe_manifest_and_existing_replacement(env):
    root, project = env
    (root/'workspaces'/project/'app.py').write_text('print("before")\n', encoding='utf-8')
    raw = {'files': [{'path': 'app.py', 'purpose': 'update app'}, {'path': 'src/store.py', 'purpose': 'storage'}]}
    manifest, dirs = service._validate_plan(project, raw)
    assert [x['operation'] for x in manifest] == ['replace', 'create']
    assert manifest[0]['before_sha']
    assert dirs == ['src']
    for bad in ('../escape.py', '.env', '/outside.py', 'src/../../bad.py', 'node_modules/code.py', 'id_rsa'):
        with pytest.raises(service.UnifiedError):
            service._validate_plan(project, {'files': [{'path': bad}]})
    with pytest.raises(service.UnifiedError):
        service._validate_plan(project, {'files': [{'path': 'app.py'}, {'path': 'APP.py'}]})


def test_attachments_are_text_only(env):
    from app.unified.schemas import AttachedText
    assert 'helper.py' in service._attachments([AttachedText(name='helper.py', content='print(1)')])
    for name in ('.env', 'credential.txt', 'dir/file.py'):
        with pytest.raises(service.UnifiedError):
            service._attachments([AttachedText(name=name, content='abc')])
    with pytest.raises(service.UnifiedError):
        service._attachments([AttachedText(name='ok.py', content='\x00')])


def test_chat_intent_auto_classifier():
    assert service._is_build('Build a todo list app', 'auto')
    assert service._is_build('Fix the failing pytest tests', 'auto')
    assert not service._is_build('How do I create a virtual environment?', 'auto')
    assert not service._is_build('Generate code for me', 'ask')
    assert service._is_build('Explain Python dataclasses', 'build')
    assert service._action('Download a ZIP of this project', 'auto') == 'export'
    assert service._action('Run app.py', 'auto') == 'execute'
    assert service._action('Explain how to create app.py', 'auto') == 'ask'


def test_sqlite_persistence_and_chat_title(env):
    _, project = env
    conv = service.new_conversation(project)
    database.append_message(conv['id'], uuid.uuid4().hex, 'user', 'Build a weather CLI')
    database.append_message(conv['id'], uuid.uuid4().hex, 'assistant', 'Done')
    detail = service.detail_conversation(conv['id'])
    assert len(detail['messages']) == 2
    assert detail['title'] == 'Build a weather CLI'
    assert database.list_conversations()[0]['id'] == conv['id']


def test_source_zip_rejects_unsafe_and_includes_only_project(env):
    root, project = env
    workspace = root/'workspaces'/project
    (workspace/'app.py').write_bytes(b'print(123)\n')
    (workspace/'README.md').write_text('hi\n', encoding='utf-8')
    (workspace/'.env').write_text('PASSWORD=abc', encoding='utf-8')
    (workspace/'node_modules').mkdir()
    (workspace/'node_modules'/'index.js').write_text('private', encoding='utf-8')
    conv = service.new_conversation(project)
    run = {'id': uuid.uuid4().hex, 'project': project, 'conversation_id': conv['id'],
           'status': 'verified', 'stage': 'packaging', 'files': [], 'events': []}
    database.save_run(run)
    service._package(run)
    zippath = service.artifact(run['id'], run['zip_key'])
    with zipfile.ZipFile(zippath) as zipf:
        names = zipf.namelist()
        assert names == ['Demo/README.md', 'Demo/app.py']
        assert zipf.read('Demo/app.py') == b'print(123)\n'
    with pytest.raises(service.UnifiedError):
        service.artifact(run['id'], 'wrong-key')


def test_artifact_rejects_file_symlinks(env):
    root, project = env
    workspace = root/'workspaces'/project
    outside = root/'outside.py'
    outside.write_text('print("secret")', encoding='utf-8')
    symlink = workspace/'shortcut.py'
    try:
        symlink.symlink_to(outside)
    except OSError:
        pytest.skip('Symlink privileges unavailable')
    assert 'shortcut.py' not in service._inventory(project)


@pytest.mark.asyncio
async def test_end_to_end_generation_docker_and_zip(env, monkeypatch):
    root, project = env
    conv = service.new_conversation(project)
    run = {'id': uuid.uuid4().hex, 'conversation_id': conv['id'], 'project': project,
           'instruction': 'Build a calculator with tests', 'action': 'build', 'build': True,
           'status': 'running', 'stage': 'queued', 'files': [], 'folders': [], 'drafts': {},
           'checks': [], 'repairs': [], 'events': [], 'verification': None, 'attachments': ''}
    database.save_run(run)
    responses = iter([
        json.dumps({'files': [{'path': 'calculator.py', 'purpose': 'addition function'},
                              {'path': 'tests/test_calculator.py', 'purpose': 'pytest tests'}]}),
        'def add(a, b):\n    return a + b\n',
        'from calculator import add\n\ndef test_add():\n    assert add(1, 2) == 3\n',
    ])

    async def model(*args, **kwargs):
        return next(responses)

    monkeypatch.setattr(service, '_model', model)
    monkeypatch.setattr(service.sandbox, 'preview', lambda *args: {'token': 'test-token'})
    monkeypatch.setattr(service.sandbox, 'apply', lambda *args: {'id': uuid.uuid4().hex})
    monkeypatch.setattr(service.sandbox, 'job_detail', lambda *args: {
        'status': 'completed', 'exit_code': 0, 'output': '1 passed in 0.1s'})
    result = await service._execute(run)
    assert 'Docker tests passed' in result
    assert run['verification'] == 'passed'
    assert run['artifact']['files'] == 2
    assert (root/'workspaces'/project/'calculator.py').is_file()
    assert (root/'workspaces'/project/'tests'/'test_calculator.py').is_file()


@pytest.mark.asyncio
async def test_bounded_python_selfrepair(env, monkeypatch):
    root, project = env
    workspace = root/'workspaces'/project
    workspace.joinpath('calculator.py').write_text('def add(a,b):\n    return a-b\n', encoding='utf-8')
    workspace.joinpath('test_calc.py').write_text('from calculator import add\n\ndef test_add():\n    assert add(2,3)==5\n', encoding='utf-8')
    run = {'id': uuid.uuid4().hex, 'conversation_id': service.new_conversation(project)['id'],
           'project': project, 'instruction': 'Fix calculator', 'status': 'running',
           'stage': 'repairing', 'files': [], 'events': [], 'repairs': []}
    database.save_run(run)

    async def model(*args, **kwargs):
        return 'def add(a,b):\n    return a+b\n'

    monkeypatch.setattr(service, '_model', model)
    assert await service._repair(run, 'FAILED test_add: -1 != 5 calculator.py', service._repair_candidates(run))
    assert workspace.joinpath('calculator.py').read_text(encoding='utf-8').endswith('return a+b\n')
    assert len(run['repairs']) == 1
    assert run['repairs'][0]['backup']


@pytest.mark.asyncio
async def test_worker_cancel_preserves_persisted_stop(env):
    _, project = env
    conv = service.new_conversation(project)
    run = {'id': uuid.uuid4().hex, 'conversation_id': conv['id'], 'project': project,
           'status': 'running', 'stage': 'generating', 'events': []}
    database.save_run(run)
    newer = database.get_run(run['id'])
    newer['status'] = 'cancel_requested'
    database.save_run(newer)
    service._record(run, 'Another generation step finished')
    assert database.get_run(run['id'])['status'] == 'cancel_requested'
    with pytest.raises(asyncio.CancelledError):
        service._check_cancel(run)


def test_install_is_safe_and_idempotent(tmp_path, monkeypatch):
    file = Path(__file__).resolve().parents[2] / 'scripts' / 'install_unified_autonomous.py'
    spec = importlib.util.spec_from_file_location('installer_unified_test', file)
    assert spec is not None and spec.loader is not None
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    backend = tmp_path/'backend'/'app'
    frontend = tmp_path/'frontend'/'src'/'app'
    backend.joinpath('unified').mkdir(parents=True)
    frontend.mkdir(parents=True)
    backend.joinpath('unified', 'routes.py').write_text('router = 1\n', encoding='utf-8')
    main = backend/'main.py'
    main.write_text('from app.release.routes import router as release_router\napp.include_router(release_router)\n', encoding='utf-8')
    page = frontend/'page.tsx'
    page.write_text('import ChatShell from "@/components/ChatShell";\nexport default function HomePage() { return <ChatShell />; }\n', encoding='utf-8')
    component = tmp_path/'frontend'/'src'/'components'/'UnifiedWorkspace.tsx'
    component.parent.mkdir(parents=True)
    component.write_text('export default function UnifiedWorkspace(){}', encoding='utf-8')
    monkeypatch.setattr(installer, 'ROOT', tmp_path)
    monkeypatch.setattr(installer, 'MAIN', main)
    monkeypatch.setattr(installer, 'PAGE', page)
    monkeypatch.setattr(installer, 'ROUTE', backend/'unified'/'routes.py')
    monkeypatch.setattr(installer, 'COMPONENT', component)
    installer.install()
    assert main.read_text().count(installer.NEW_MOUNT) == 1
    installer.install()
    assert main.read_text().count(installer.NEW_IMPORT) == 1
    assert 'UnifiedWorkspace' in page.read_text()
    assert len(list((tmp_path/'data'/'backups'/'unified').glob('*'))) == 2

@pytest.mark.asyncio
async def test_send_autonomous_end_to_end_with_chat_history(env, monkeypatch):
    root, project = env
    conv = service.new_conversation(project)
    token = service.grant(project, True)['grant_token']
    responses = iter([
        json.dumps({'files': [{'path': 'app.py', 'purpose': 'small starter app'}]}),
        'print("hello from local AI")\n',
    ])

    async def fake_model(*args, **kwargs):
        return next(responses)

    monkeypatch.setattr(service, '_model', fake_model)
    monkeypatch.setattr(service.sandbox, 'preview', lambda *args: {'token': 'token'})
    monkeypatch.setattr(service.sandbox, 'apply', lambda *args: {'id': uuid.uuid4().hex})
    monkeypatch.setattr(service.sandbox, 'job_detail', lambda *args: {
        'status': 'completed', 'exit_code': 0, 'output': 'syntax ok'})
    from app.unified.schemas import SendRequest
    run = await service.send(SendRequest(conversation_id=conv['id'], text='Create a hello world Python program',
                                        mode='auto', grant_token=token))
    for _ in range(30):
        await asyncio.sleep(.01)
        if service.get_run(run['id'])['status'] in service._READY:
            break
    final = service.get_run(run['id'])
    assert final['status'] == 'unverified'   # syntax-only is not functional proof
    assert final['verification'] == 'syntax_only'
    assert final['artifact']['url'].startswith('/api/unified/artifacts/')
    assert (root/'workspaces'/project/'app.py').is_file()
    assert len(service.detail_conversation(conv['id'])['messages']) == 2
    assert service.read_file(run['id'], 'app.py')['content'].startswith('print(')
    assert service._ACTIVE is None


@pytest.mark.asyncio
async def test_package_existing_project_without_new_generation(env, monkeypatch):
    root, project = env
    (root/'workspaces'/project/'app.py').write_text('print(42)\n', encoding='utf-8')
    conv = service.new_conversation(project)
    from app.unified.schemas import SendRequest
    token = service.grant(project, True)['grant_token']
    run = await service.send(SendRequest(conversation_id=conv['id'], text='Download a zip of this project',
                                        grant_token=token))
    for _ in range(25):
        await asyncio.sleep(.01)
        if service.get_run(run['id'])['status'] in service._READY:
            break
    final = service.get_run(run['id'])
    assert final['status'] == 'unverified'  # export does not imply tests passed
    assert final['files'] == []
    assert final['artifact']['files'] == 1
    assert (root/'workspaces'/project/'app.py').read_text(encoding='utf-8') == 'print(42)\n'


@pytest.mark.asyncio
async def test_execute_file_uses_only_fixed_docker_preset(env, monkeypatch):
    root, project = env
    (root/'workspaces'/project/'app.py').write_text('print(5)\n', encoding='utf-8')
    conv = service.new_conversation(project)
    token = service.grant(project, True)['grant_token']
    seen = []
    def preview(*args):
        seen.append(args)
        return {'token': 'mock'}
    monkeypatch.setattr(service.sandbox, 'preview', preview)
    monkeypatch.setattr(service.sandbox, 'apply', lambda *args: {'id': uuid.uuid4().hex})
    monkeypatch.setattr(service.sandbox, 'job_detail', lambda *args: {'status': 'completed', 'exit_code': 0, 'output': '5'})
    from app.unified.schemas import SendRequest
    started = await service.send(SendRequest(conversation_id=conv['id'], text='Run app.py', grant_token=token))
    for _ in range(25):
        await asyncio.sleep(.01)
        if service.get_run(started['id'])['status'] in service._READY:
            break
    final = service.get_run(started['id'])
    assert final['status'] == 'verified'
    assert seen == [(project, 'python_run', 'app.py')]
    assert final['checks'][0]['output'] == '5'
