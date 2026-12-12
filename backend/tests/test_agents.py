"""Stage 8 tests. No Ollama generation or Docker execution during unit tests."""
import pytest
from fastapi.testclient import TestClient

from app.agents import database, service, graph
from app.agents.graph import AgentError
from app.agents.schemas import StartRequest, TestRequest as VerificationRequest
from app.filetools import config as paths
from app.filetools import service as files


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    project = root / "demo"
    project.mkdir(parents=True)
    (project / "main.py").write_bytes(b"print('before')\n")
    monkeypatch.setattr(paths, "WORKSPACES", root)
    monkeypatch.setattr(paths, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(database, "DB", tmp_path / "agent_tasks.db")
    return project


def test_sqlite_task_roundtrip(workspace):
    item = {"id": "a" * 32, "project": "demo", "instruction": "Change a file", "status": "planned"}
    database.save(item)
    assert database.get(item["id"])["status"] == "planned"
    assert len(database.list_tasks()) == 1
    assert database.DB.exists()


def test_plan_rejects_parent_escape(workspace):
    with pytest.raises(AgentError):
        graph.validate_step("demo", {"path": "../secret.py", "operation": "create"})
    with pytest.raises(AgentError):
        graph.validate_step("demo", {"path": ".env", "operation": "create"})


def test_plan_rejects_unknown_paths_and_deletes(workspace):
    with pytest.raises(AgentError):
        graph.validate_step("demo", {"path": "missing/no.py", "operation": "create"})
    with pytest.raises(AgentError):
        graph.validate_step("demo", {"path": "main.py", "operation": "delete"})
    with pytest.raises(AgentError):
        graph.validate_step("demo", {"path": "main.py", "operation": "create"})
    assert graph.validate_step("demo", {"path": "main.py", "operation": "replace"})["path"] == "main.py"


@pytest.mark.asyncio
async def test_task_proposes_but_does_not_write(workspace, monkeypatch):
    async def fake_model(system, user, max_tokens):
        if 'Root entries:' in user:
            return {"summary": "Make helper", "steps": [{"path": "helper.py", "operation": "create", "purpose": "An example"}]}
        return {"content": "def add(a, b):\n    return a + b\n"}
    monkeypatch.setattr(graph, "model_json", fake_model)
    result = await service.create_task(StartRequest(project="demo", instruction="Create helper addition function"))
    assert result["status"] == "awaiting_edit_approval"
    assert not (workspace / "helper.py").exists()
    assert "+def add(a, b):" in result["edit_preview"]["diff"]
    assert result["steps"][0]["path"] == "helper.py"


@pytest.mark.asyncio
async def test_approved_change_uses_stage5_and_requires_test(workspace, monkeypatch):
    async def fake_model(system, user, max_tokens):
        if 'Root entries:' in user:
            return {"summary": "Make helper", "steps": [{"path": "helper.py", "operation": "create", "purpose": "An example"}]}
        return {"content": "print(2 + 3)\n"}
    monkeypatch.setattr(graph, "model_json", fake_model)
    item = await service.create_task(StartRequest(project="demo", instruction="Create helper.py that prints addition"))
    applied = await service.approve_edit(item["id"])
    assert applied["status"] == "awaiting_test_selection"
    assert (workspace / "helper.py").read_bytes() == b"print(2 + 3)\n"
    assert applied["edits"][0]["operation"] == "create"
    assert service.finish_unverified(item["id"])["status"] == "completed_unverified"


@pytest.mark.asyncio
async def test_test_execution_requires_second_approval(workspace, monkeypatch):
    async def fake_model(system, user, max_tokens):
        if 'Root entries:' in user:
            return {"summary": "Make helper", "steps": [{"path": "helper.py", "operation": "create", "purpose": "An example"}]}
        return {"content": "print(1)\n"}
    monkeypatch.setattr(graph, "model_json", fake_model)
    item = await service.create_task(StartRequest(project="demo", instruction="Create helper.py that prints one"))
    await service.approve_edit(item["id"])
    calls = []
    def fake_preview(project, preset, target):
        calls.append((project, preset, target))
        return {"token": "fake", "image": "fixture", "command": "python -B helper.py", "source_files": 2}
    def fake_apply(token):
        assert token == "fake"
        return {"id": "b" * 32, "status": "queued", "exit_code": None, "output": "", "summary": "Queued"}
    monkeypatch.setattr(service.sandbox, "preview", fake_preview)
    monkeypatch.setattr(service.sandbox, "apply", fake_apply)
    prepared = service.prepare_test(item["id"], VerificationRequest(preset="python_syntax", target="helper.py"))
    assert prepared["status"] == "awaiting_test_approval"
    assert calls == [("demo", "python_syntax", "helper.py")]
    running = service.approve_test(item["id"])
    assert running["status"] == "running_tests"


def test_file_preview_refresh_replaces_expired_in_memory_token(workspace):
    task = {"id": "c" * 32, "project": "demo", "instruction": "Edit main", "status": "drafting",
            "proposal": None, "edits": [], "index": 0}
    database.save(task)
    prop = {"path": "main.py", "operation": "replace", "content": "print('after')\n"}
    service._file_preview(task, prop)
    files._pending.clear()  # simulate backend restart
    refreshed = service.refresh_edit(task["id"])
    assert refreshed["status"] == "awaiting_edit_approval"
    assert refreshed["edit_preview"]["token"] in files._pending

@pytest.mark.asyncio
async def test_second_file_requires_separate_approval(workspace, monkeypatch):
    async def fake_model(system, user, max_tokens):
        if 'Root entries:' in user:
            return {"summary": "Two files", "steps": [
                {"path": "first.py", "operation": "create", "purpose": "One"},
                {"path": "second.py", "operation": "create", "purpose": "Two"},
            ]}
        if 'Current file: first.py' in user:
            return {"content": "print('first')\n"}
        return {"content": "print('second')\n"}
    monkeypatch.setattr(graph, "model_json", fake_model)
    first = await service.create_task(StartRequest(project="demo", instruction="Create first.py and second.py"))
    second = await service.approve_edit(first["id"])
    assert second["status"] == "awaiting_edit_approval"
    assert (workspace / "first.py").exists()
    assert not (workspace / "second.py").exists()
    assert second["edit_preview"]["path"] == "second.py"
    third = await service.approve_edit(first["id"])
    assert third["status"] == "awaiting_test_selection"
    assert (workspace / "second.py").exists()


@pytest.mark.asyncio
async def test_preview_rejected_when_file_changes_before_approval(workspace, monkeypatch):
    async def fake_model(system, user, max_tokens):
        if 'Root entries:' in user:
            return {"summary": "Change existing", "steps": [
                {"path": "main.py", "operation": "replace", "purpose": "Change output"}]}
        return {"content": "print('new')\n"}
    monkeypatch.setattr(graph, "model_json", fake_model)
    task = await service.create_task(StartRequest(project="demo", instruction="Replace main.py output with new"))
    (workspace / "main.py").write_bytes(b"print('external edit')\n")
    with pytest.raises(AgentError):
        await service.approve_edit(task["id"])
    assert (workspace / "main.py").read_bytes() == b"print('external edit')\n"


def test_json_model_parser_is_strict():
    assert graph.parse_object('{"content": "hello"}') == {"content": "hello"}
    with pytest.raises(AgentError):
        graph.parse_object('Here is the code: print(1)')
    with pytest.raises(AgentError):
        graph.parse_object('[1, 2]')
