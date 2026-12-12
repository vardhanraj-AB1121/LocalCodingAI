"""Stage 9 safety tests; no real Ollama, Docker or host commands."""
from __future__ import annotations
import asyncio
import copy
from pathlib import Path
import pytest

from app.autopilot import database, service
from app.autopilot.schemas import CreateRun
from app.filetools import config as paths
from app.agents import service as agent


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    folder = root / "demo"
    folder.mkdir(parents=True)
    (folder / "main.py").write_bytes(b"print('old')\n")
    monkeypatch.setattr(paths, "WORKSPACES", root)
    monkeypatch.setattr(paths, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(database, "DB", tmp_path / "autopilot.db")
    monkeypatch.setattr(service, "_ACTIVE", None)
    monkeypatch.setattr(service, "_WORKER", None)
    return folder


def fake_task():
    content = "print('new')\n"
    return {"id": "a" * 32, "project": "demo", "status": "awaiting_edit_approval",
            "instruction": "Replace main.py output", "summary": "Update output",
            "steps": [{"path": "main.py", "operation": "replace", "purpose": "Update printing"}],
            "index": 0, "edits": [], "repairs": 0,
            "proposal": {"path": "main.py", "operation": "replace", "content": content},
            "edit_preview": {"path": "main.py", "operation": "replace", "diff": "-old\n+new\n",
                             "after_sha256": "hash", "token": "sensitive_token"},
            "job": None}


@pytest.fixture
def model(workspace, monkeypatch):
    state = fake_task()
    async def create(_):
        return copy.deepcopy(state)
    def get(_):
        return copy.deepcopy(state)
    monkeypatch.setattr(agent, "create_task", create)
    monkeypatch.setattr(agent, "get_task", get)
    return state


@pytest.mark.asyncio
async def test_creating_run_does_not_modify_files(workspace, model):
    run = await service.create_run(CreateRun(
        project="demo", instruction="Replace main.py output", test_preset="python_syntax", test_target="main.py"))
    assert run["status"] == "awaiting_scope_approval"
    assert (workspace / "main.py").read_bytes() == b"print('old')\n"
    assert "sensitive_token" not in str(run)
    assert len(database.list_runs()) == 1


@pytest.mark.asyncio
async def test_authorize_rejects_wrong_fingerprint(model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    with pytest.raises(service.AutoError):
        await service.authorize(run["id"], "0" * 64)
    assert database.get(run["id"])["granted"] is False


@pytest.mark.asyncio
async def test_auto_rejects_delete_and_extra_path(model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    task = copy.deepcopy(model)
    task["proposal"]["operation"] = "delete"
    with pytest.raises(service.AutoError):
        service._validate_proposal(database.get(run["id"]), task)
    task["proposal"]["operation"] = "replace"
    task["proposal"]["path"] = "unexpected.py"
    with pytest.raises(service.AutoError):
        service._validate_proposal(database.get(run["id"]), task)


@pytest.mark.asyncio
async def test_auto_rejects_large_change(model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    task = copy.deepcopy(model)
    task["proposal"]["content"] = "x" * (service.MAX_EDIT_BYTES + 1)
    with pytest.raises(service.AutoError):
        service._validate_proposal(database.get(run["id"]), task)


@pytest.mark.asyncio
async def test_auto_rejects_escaped_path(model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    task = copy.deepcopy(model)
    task["steps"][0]["path"] = "../outside.py"
    with pytest.raises(service.AutoError):
        service._validate_plan(database.get(run["id"]), task)


@pytest.mark.asyncio
async def test_cancel_before_authorization_does_not_write(workspace, model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    after = service.cancel(run["id"])
    assert after["status"] == "cancelled"
    assert (workspace / "main.py").read_bytes() == b"print('old')\n"


@pytest.mark.asyncio
async def test_background_success_with_mocked_stage8(workspace, model, monkeypatch):
    calls = []
    async def approve_edit(_):
        calls.append("edit")
        model["edits"].append({"path": "main.py", "operation": "replace", "backup": "old.bak"})
        model["status"] = "awaiting_test_selection"
        (workspace / "main.py").write_bytes(b"print('new')\n")
        return copy.deepcopy(model)
    def prepare_test(_, __):
        calls.append("preview_test")
        model["status"] = "awaiting_test_approval"
        return copy.deepcopy(model)
    def approve_test(_):
        calls.append("docker")
        model["status"] = "running_tests"
        model["job"] = {"status": "queued", "exit_code": None, "output": "", "summary": "Queued"}
        return copy.deepcopy(model)
    def get(_):
        if model["status"] == "running_tests":
            model["status"] = "verified"
            model["job"] = {"status": "completed", "exit_code": 0,
                            "output": "ok", "summary": "Passed"}
        return copy.deepcopy(model)
    monkeypatch.setattr(agent, "get_task", get)
    monkeypatch.setattr(agent, "approve_edit", approve_edit)
    monkeypatch.setattr(agent, "prepare_test", prepare_test)
    monkeypatch.setattr(agent, "approve_test", approve_test)
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output",
        test_preset="python_syntax", test_target="main.py"))
    started = await service.authorize(run["id"], run["reviewed_fingerprint"])
    assert started["granted"] is True
    await asyncio.wait_for(service._WORKER, timeout=3)
    finished = service.get_run(run["id"])
    assert finished["status"] == "verified"
    assert calls == ["edit", "preview_test", "docker"]
    assert (workspace / "main.py").read_bytes() == b"print('new')\n"


@pytest.mark.asyncio
async def test_pause_after_restart_requires_new_authorization(model, monkeypatch):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    saved = database.get(run["id"])
    saved["status"] = "running"
    database.save(saved)
    monkeypatch.setattr(service, "_ACTIVE", None)
    reloaded = service.get_run(run["id"])
    assert reloaded["status"] == "paused_restart"
    with pytest.raises(service.AutoError):
        await service.authorize(run["id"], run["reviewed_fingerprint"])


def test_cancel_request_is_not_lost_in_worker_save(model):
    run = {"id": "b" * 32, "project": "demo", "status": "running", "events": [],
           "note": "run", "test_preset": "pytest", "test_target": "", "stage8_task_id": "a" * 32}
    database.save(run)
    stale = copy.deepcopy(run)
    updated = copy.deepcopy(run)
    updated["status"] = "cancel_requested"
    database.save(updated)
    service._save(stale, "running", "progress")
    assert database.get(run["id"])["status"] == "cancel_requested"

@pytest.mark.asyncio
async def test_failure_triggers_bounded_repair(workspace, model, monkeypatch):
    """Mocked failure goes to an approved-scope replacement, then Docker retry."""
    calls = []
    model["status"] = "test_failed"
    model["edits"] = [{"path": "main.py", "operation": "replace", "backup": "old.bak"}]
    model["job"] = {"status": "failed", "exit_code": 1, "output": "AssertionError", "summary": "Fail"}
    async def repair(_):
        calls.append("repair")
        model["repairs"] += 1
        model["status"] = "awaiting_edit_approval"
        model["proposal"]["content"] = "print('fixed')\n"
        return copy.deepcopy(model)
    async def edit(_):
        calls.append("edit")
        model["edits"].append({"path": "main.py", "operation": "replace"})
        model["status"] = "awaiting_test_selection"
        return copy.deepcopy(model)
    def prepare(_, __):
        calls.append("preview_test")
        model["status"] = "awaiting_test_approval"
    def approve(_):
        calls.append("docker")
        model["status"] = "verified"
        return copy.deepcopy(model)
    monkeypatch.setattr(agent, "prepare_repair", repair)
    monkeypatch.setattr(agent, "approve_edit", edit)
    monkeypatch.setattr(agent, "prepare_test", prepare)
    monkeypatch.setattr(agent, "approve_test", approve)
    # Create a test run normally, then simulate a failed selected Docker check.
    model["status"] = "awaiting_edit_approval"
    model["edits"] = []
    model["repairs"] = 0
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    model["status"] = "test_failed"
    model["edits"] = [{"path": "main.py", "operation": "replace"}]
    saved = database.get(run["id"])
    saved["status"] = "running"
    saved["granted"] = True
    database.save(saved)
    await service._execute(run["id"])
    assert database.get(run["id"])["status"] == "verified"
    assert calls == ["repair", "edit", "preview_test", "docker"]


@pytest.mark.asyncio
async def test_repair_exhaustion_stops_without_extra_edits(model):
    run = await service.create_run(CreateRun(project="demo", instruction="Replace main.py output"))
    model["status"] = "test_failed"
    model["repairs"] = service.MAX_REPAIRS
    saved = database.get(run["id"])
    saved["status"] = "running"
    database.save(saved)
    await service._execute(run["id"])
    assert database.get(run["id"])["status"] == "needs_review"
    assert model["repairs"] == service.MAX_REPAIRS
