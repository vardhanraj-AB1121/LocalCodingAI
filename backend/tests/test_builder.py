"""Stage 11 isolated tests: no Ollama model or Docker daemon required."""
from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.builder import database, service
from app.builder.routes import router
from app.builder.schemas import CreateRequest
from app.filetools import config as filecfg


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    root = tmp_path / "workspaces"
    root.mkdir()
    project = root / "Example"
    project.mkdir()
    (project / "existing.py").write_bytes(b"print('old')\n")
    monkeypatch.setattr(filecfg, "WORKSPACES", root)
    monkeypatch.setattr(filecfg, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(database, "DB", tmp_path / "builder.db")
    monkeypatch.setattr(service.sandbox, "preview", lambda project, preset, target:
                        {"token": "mock-container-preview", "project": project, "preset": preset})
    monkeypatch.setattr(service.sandbox, "apply", lambda token:
                        {"id": "a" * 32, "status": "queued"})
    monkeypatch.setattr(service.sandbox, "job_detail", lambda job_id:
                        {"id": job_id, "status": "completed", "exit_code": 0, "output": "ok"})
    return project


def fake_model(monkeypatch, manifest, contents):
    async def answer(system, prompt, tokens):
        if "FILE MANIFEST" in system:
            return {"summary": "Create sample program", "files": manifest}
        for path, content in contents.items():
            if f"CURRENT FILE: {path}\n" in prompt:
                return {"content": content}
        raise AssertionError("Unexpected model request")
    monkeypatch.setattr(service, "_ask_json", answer)


def make_request(preset="python_syntax", target="src/main.py"):
    return CreateRequest(project="Example", instruction="Create a small Python program with unit tests", test_preset=preset, test_target=target)


def standard_plan():
    return [
        {"path": "src/main.py", "operation": "create", "purpose": "Main application"},
        {"path": "tests/test_main.py", "operation": "create", "purpose": "Unit test"},
    ]


def start_and_draft(monkeypatch, preset="python_syntax", target="src/main.py"):
    fake_model(monkeypatch, standard_plan(), {"src/main.py": "print('hello')\n", "tests/test_main.py": "def test_ok(): assert 1 + 1 == 2\n"})
    run = asyncio.run(service.create_run(make_request(preset, target)))
    for _ in range(2):
        run = asyncio.run(service.draft_next(run["id"]))
    return run


def test_planning_and_drafting_do_not_write(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    assert run["status"] == "awaiting_approval"
    assert run["drafted"] == 2
    assert not (workspace / "src").exists()
    assert not (workspace / "tests").exists()
    assert run["fingerprint"] and len(run["fingerprint"]) == 64
    assert "+print('hello')" in run["files"][0]["diff"]


def test_authorized_applies_nested_files_and_verifies(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    result = asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    assert result["status"] == "verifying"
    assert (workspace / "src" / "main.py").read_bytes() == b"print('hello')\n"
    assert (workspace / "tests" / "test_main.py").is_file()
    assert len(result["applied"]) == 4  # 2 folders + 2 source files
    finished = service.get_run(run["id"])
    assert finished["status"] == "verified"
    assert finished["verification"]["exit_code"] == 0


def test_wrong_approval_rejected_no_writes(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    with pytest.raises(service.BuilderError):
        asyncio.run(service.authorize(run["id"], "0" * 64, True))
    assert not (workspace / "src").exists()


def test_no_ack_rejected(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    with pytest.raises(service.BuilderError):
        asyncio.run(service.authorize(run["id"], run["fingerprint"], False))
    assert not (workspace / "src").exists()


def test_single_use_approval(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    with pytest.raises(service.BuilderError):
        asyncio.run(service.authorize(run["id"], run["fingerprint"], True))


def test_stale_file_blocks_all_writes(workspace, monkeypatch):
    plan = [{"path": "existing.py", "operation": "replace", "purpose": "Improve the existing app"},
            {"path": "src/main.py", "operation": "create", "purpose": "Create a new app"}]
    fake_model(monkeypatch, plan, {"existing.py": "print('new')\n", "src/main.py": "print('hi')\n"})
    run = asyncio.run(service.create_run(make_request(target="existing.py")))
    run = asyncio.run(service.draft_next(run["id"]))
    run = asyncio.run(service.draft_next(run["id"]))
    (workspace / "existing.py").write_bytes(b"print('outside change')\n")
    with pytest.raises(service.BuilderError, match="changed"):
        asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    assert not (workspace / "src").exists()


def test_replacement_creates_backup(workspace, monkeypatch):
    plan = [{"path": "existing.py", "operation": "replace", "purpose": "Fix original output"}]
    fake_model(monkeypatch, plan, {"existing.py": "print('new')\n"})
    run = asyncio.run(service.create_run(make_request(target="existing.py")))
    run = asyncio.run(service.draft_next(run["id"]))
    result = asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    assert (workspace / "existing.py").read_bytes() == b"print('new')\n"
    assert result["applied"][0]["backup"]
    assert Path(result["applied"][0]["backup"]).read_bytes() == b"print('old')\n"


@pytest.mark.parametrize("path", ["../escape.py", "src/../../secret.py", "C:/secret.py", "node_modules/x.py", ".env", "src/.env", "/outside.py", "src\\app.py"])
def test_forbidden_file_paths(workspace, monkeypatch, path):
    fake_model(monkeypatch, [{"path": path, "operation": "create", "purpose": "Invalid path"}], {})
    with pytest.raises(service.BuilderError):
        asyncio.run(service.create_run(make_request(target="existing.py")))


def test_duplicate_paths_rejected(workspace, monkeypatch):
    fake_model(monkeypatch, [{"path": "src/app.py", "operation": "create", "purpose": "First"},
                             {"path": "src/APP.py", "operation": "create", "purpose": "Second"}], {})
    with pytest.raises(service.BuilderError, match="Duplicate"):
        asyncio.run(service.create_run(make_request(target="existing.py")))


def test_more_than_twelve_rejected(workspace, monkeypatch):
    fake_model(monkeypatch, [{"path": f"f{i}.py", "operation": "create", "purpose": "Test file"} for i in range(13)], {})
    with pytest.raises(service.BuilderError, match="1–12"):
        asyncio.run(service.create_run(make_request(target="existing.py")))


def test_invalid_test_target_rejected(workspace, monkeypatch):
    fake_model(monkeypatch, standard_plan(), {})
    with pytest.raises(service.BuilderError, match="target"):
        asyncio.run(service.create_run(make_request(target="missing.py")))


def test_no_deletions_allowed(workspace, monkeypatch):
    fake_model(monkeypatch, [{"path": "existing.py", "operation": "delete", "purpose": "remove"}], {})
    with pytest.raises(service.BuilderError):
        asyncio.run(service.create_run(make_request(target="existing.py")))


def test_docker_start_failure_preserves_applied_files(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    def broken(*args):
        raise sandbox_error("Docker unavailable")
    from app.sandbox.config import SandboxError as sandbox_error
    monkeypatch.setattr(service.sandbox, "preview", broken)
    outcome = asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    assert outcome["status"] == "needs_review"
    assert (workspace / "src" / "main.py").is_file()
    assert "Docker" in outcome["note"]


def test_routes_validate_requests(workspace, monkeypatch):
    fake_model(monkeypatch, standard_plan(), {"src/main.py": "print('hello')\n", "tests/test_main.py": "def test_ok(): pass\n"})
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    result = client.post("/builder/runs", json=make_request().model_dump())
    assert result.status_code == 200
    run_id = result.json()["id"]
    assert client.get(f"/builder/runs/{run_id}").status_code == 200
    assert client.post(f"/builder/runs/{run_id}/draft-next").status_code == 200
    assert client.get("/builder/projects").json()["projects"] == ["Example"]
    assert client.post(f"/builder/runs/{run_id}/authorize", json={"fingerprint": "f" * 64, "scope_acknowledged": True}).status_code == 409


def test_database_persists_between_reads(workspace, monkeypatch):
    run = start_and_draft(monkeypatch)
    assert database.get(run["id"])["files"][1]["content"] == "def test_ok(): assert 1 + 1 == 2\n"
    assert database.list_runs()[0]["id"] == run["id"]


def test_missing_project_rejected(workspace, monkeypatch):
    fake_model(monkeypatch, standard_plan(), {})
    with pytest.raises(service.BuilderError):
        asyncio.run(service.create_run(CreateRequest(project="Missing", instruction="Build an example program", test_target="app.py")))
