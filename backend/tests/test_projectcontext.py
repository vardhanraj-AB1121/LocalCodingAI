"""Stage 13 regression coverage: persistence, isolation, bounded scans and safe routes."""
from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.filetools import config as path_cfg
from app.repository import config as repo_cfg
from app.projectcontext import database, service
from app.projectcontext.routes import router
from app.projectcontext.schemas import AskRequest, NoteRequest


@pytest.fixture()
def setup_context(tmp_path, monkeypatch):
    root = tmp_path / 'workspaces'
    root.mkdir()
    (root / 'Demo').mkdir()
    (root / 'Other').mkdir()
    monkeypatch.setattr(path_cfg, 'WORKSPACES', root)
    monkeypatch.setattr(repo_cfg, 'WORKSPACES', root)
    monkeypatch.setattr(database, 'DB', tmp_path / 'sqlite' / 'context.db')
    (root / 'Demo' / 'calculator.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    return root


def test_projects(setup_context):
    assert service.projects()['projects'] == ['Demo', 'Other']


def test_index_and_second_scan_no_changes(setup_context):
    first = service.index('Demo')
    assert first['revision'] == 1
    assert first['added'] == 1
    assert first['partial'] is False
    assert first['symbols'] >= 1
    again = service.index('Demo')
    assert again['revision'] == 2
    assert again['changes'] == 0


def test_file_change_and_removed_detected(setup_context):
    service.index('Demo')
    p = setup_context / 'Demo' / 'calculator.py'
    p.write_text('def add(a, b):\n    return a - b\n', encoding='utf-8')
    second = service.index('Demo')
    assert second['modified'] == 1
    p.unlink()
    third = service.index('Demo')
    assert third['removed'] == 1
    assert database.snapshot('Demo')['files'] == []


def test_python_symbols_extracted_without_tree_sitter(setup_context, monkeypatch):
    monkeypatch.setattr(service, 'extract_symbols', lambda item: [])
    stats = service.index('Demo')
    assert stats['symbols'] == 1
    assert database.snapshot('Demo')['symbols'][0]['name'] == 'add'


def test_path_rejected(setup_context):
    for value in ['..', '../Demo', 'nonexistent', 'C:/Windows', '.hidden']:
        with pytest.raises(service.ContextError):
            service.index(value)


def test_symlink_ignored(setup_context, tmp_path):
    external = tmp_path / 'external.py'
    external.write_text('SECRET = True\n', encoding='utf-8')
    link = setup_context / 'Demo' / 'external.py'
    try:
        link.symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip('Symlinks not allowed in test environment')
    service.index('Demo')
    assert all(f['path'] != 'external.py' for f in database.snapshot('Demo')['files'])


def test_secret_named_files_and_dirs_skipped(setup_context):
    (setup_context / 'Demo' / '.env').write_text('TOKEN=never\n')
    secret_dir = setup_context / 'Demo' / 'my-secrets'
    secret_dir.mkdir()
    (secret_dir / 'key.py').write_text('TOKEN=never\n')
    service.index('Demo')
    assert len(database.snapshot('Demo')['files']) == 1


def test_notes_isolated_and_can_delete(setup_context):
    request = NoteRequest(project='Demo', kind='decision', title='Use SQLite',
                          content='No cloud services')
    note = service.add_note(request)
    assert len(service.notes('Demo')['notes']) == 1
    assert service.notes('Other')['notes'] == []
    assert service.delete_note('Demo', note['id'])['deleted'] is True
    assert service.notes('Demo')['notes'] == []
    with pytest.raises(service.ContextError):
        service.delete_note('Demo', note['id'])


def test_note_limit(setup_context):
    for i in range(100):
        database.insert_note('Demo', 'finding', f'f{i}', 'hello')
    with pytest.raises(ValueError, match='limit'):
        database.insert_note('Demo', 'finding', 'overflow', 'extra')


def test_brief_contains_notes_not_source_content(setup_context):
    (setup_context / 'Demo' / 'calculator.py').write_text('def INTERNALSECRET123(a,b):\n    return a + b\n')
    service.index('Demo')
    service.add_note(NoteRequest(project='Demo', kind='requirement', title='Use offline mode',
                                 content='No external APIs'))
    report = service.brief('Demo')
    assert 'No external APIs' in report['text']
    # The context database stores only symbol metadata, never source bodies.
    with sqlite3.connect(database.DB) as db:
        row = db.execute('SELECT files_json FROM snapshots WHERE project=?', ('Demo',)).fetchone()
    assert 'return a + b' not in row[0]


def test_project_isolation(setup_context):
    service.index('Demo')
    assert service.overview('Other')['indexed'] is False
    assert database.changes('Other') == []


def test_partial_scan_does_not_infer_deletions(setup_context):
    service.index('Demo')
    prior = database.snapshot('Demo')
    result = database.save_snapshot('Demo', [], [], partial=True)
    assert result['removed'] == 0
    assert database.snapshot('Demo')['files'] == prior['files']


def test_timeline_uses_prior_stage_summaries(setup_context):
    service.index('Demo')
    db_file = database.DB.parent / 'selfrepair_runs.db'
    with sqlite3.connect(db_file) as db:
        db.execute('CREATE TABLE selfrepair_runs(id TEXT, project TEXT, updated_at TEXT, payload TEXT)')
        db.execute('INSERT INTO selfrepair_runs VALUES(?,?,?,?)',
                   ('x'*32, 'Demo', database.now(), json.dumps({
                       'project': 'Demo', 'instruction': 'Fix add()', 'status': 'verified',
                       'updated_at': database.now(), 'edits': [{'diff':'untrusted code'}]
                   })))
    result = service.timeline('Demo')['events']
    assert any(x.get('status') == 'verified' for x in result)
    assert 'untrusted code' not in json.dumps(result)


def test_missing_database_not_created_for_prior_stage(setup_context):
    service.timeline('Demo')
    assert not (database.DB.parent / 'builder_runs.db').exists()


def test_ask_needs_index(setup_context):
    import asyncio
    with pytest.raises(service.ContextError, match='Index'):
        asyncio.run(service.ask(AskRequest(project='Demo', question='What does add do?')))


@pytest.mark.asyncio
async def test_ask_local_model_mocked(setup_context, monkeypatch):
    service.index('Demo')
    called = []

    class Reply:
        def raise_for_status(self):
            return None
        def json(self):
            return {"message": {"content": "calculator.py adds two values."}}

    class FakeClient:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def post(self, url, json):
            called.append((url, json))
            return Reply()

    monkeypatch.setattr(service.httpx, 'AsyncClient', FakeClient)
    result = await service.ask(AskRequest(project='Demo', question='Where is add defined?'))
    assert 'calculator.py' in result['answer']
    assert 'calculator.py' in [x['path'] for x in result['sources']]
    assert called[0][0].endswith('/api/chat')
    assert called[0][1]['stream'] is False


def test_routes(setup_context):
    api = FastAPI()
    api.include_router(router)
    client = TestClient(api)
    assert client.get('/context/projects').status_code == 200
    assert client.get('/context/project/Demo').json()['indexed'] is False
    assert client.post('/context/index', json={'project': 'Demo'}).status_code == 200
    note = client.post('/context/notes', json={
        'project': 'Demo', 'kind': 'decision', 'title': 'Keep local', 'content': 'sqlite only',
    })
    assert note.status_code == 200
    assert client.get('/context/notes/Demo').json()['notes'][0]['title'] == 'Keep local'
    assert client.delete(f"/context/notes/Demo/{note.json()['id']}").status_code == 200
    assert client.get('/context/brief/Demo').json()['indexed'] is True
    assert client.get('/context/timeline/Demo').status_code == 200
    assert client.get('/context/project/../..').status_code in (400, 404, 422)
    assert client.post('/context/ask', json={'project': 'Demo', 'question': ''}).status_code == 422


def test_installer_is_idempotent_and_keeps_backup(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'install_stage13.py'
    if not script.exists():
        pytest.skip('Installer not present in test tree')
    spec = importlib.util.spec_from_file_location('install_stage13', script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    main = tmp_path / 'main.py'
    main.write_text('from app.selfrepair.routes import router as selfrepair_router\n'
                    'app.include_router(selfrepair_router)\n', encoding='utf-8')
    routes = tmp_path / 'routes.py'
    routes.write_text('# test')
    monkeypatch.setattr(module, 'MAIN', main)
    monkeypatch.setattr(module, 'ROUTES', routes)
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    module.install()
    module.install()
    contents = main.read_text()
    assert contents.count(module.NEW_IMPORT) == 1
    assert contents.count(module.NEW_MOUNT) == 1
    assert len(list((tmp_path / 'data' / 'backups' / 'stage13').glob('*.bak'))) == 1
