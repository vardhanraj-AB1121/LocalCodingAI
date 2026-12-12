"""Stage 12 isolated tests. No Docker or Ollama needed."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.filetools import config as cfg
from app.selfrepair import database, service
from app.selfrepair.routes import router
from app.selfrepair.schemas import CreateRequest


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    demo = root / "Stage12Demo"
    (demo / "src").mkdir(parents=True)
    (demo / "tests").mkdir()
    (demo / "src" / "task_store.py").write_bytes(b"def add(a,b):\n    return a-b\n")
    (demo / "app.py").write_bytes(b"from src.task_store import add\nprint(add(2,3))\n")
    (demo / "tests" / "test_task_store.py").write_text("def test_a():\n    assert True\n")
    (demo / ".env").write_text("FAKE_SECRET=VALUE")
    monkeypatch.setattr(cfg, "WORKSPACES", root)
    monkeypatch.setattr(cfg, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(database, "DB", tmp_path / "repair.sqlite3")
    monkeypatch.setattr(service, "_ACTIVE", None)
    monkeypatch.setattr(service, "_WORKER", None)
    service._CURRENT_JOB.clear()
    yield demo
    service._CURRENT_JOB.clear()


def req(paths=None):
    return CreateRequest(project="Stage12Demo", instruction="Make existing pytest tests pass safely", allowed_paths=paths or ["src/task_store.py"])


def test_create_is_read_only_and_persistent(workspace):
    before = (workspace / "src" / "task_store.py").read_bytes()
    run = service.create_run(req())
    assert run["status"] == "awaiting_approval"
    assert (workspace / "src" / "task_store.py").read_bytes() == before
    assert database.get(run["id"])["id"] == run["id"]
    assert len(run["fingerprint"]) == 64
    assert not run.get("authorized")


@pytest.mark.parametrize("bad", ["../private.py", "/etc/passwd", "D:/private.py", ".env",
                                         "tests/test_task_store.py", "test_root.py", "conftest.py", "src/missing.py", "src/.hidden.py", "src/task_store.js"])
def test_scope_rejects_unsafe_or_non_source_paths(workspace, bad):
    with pytest.raises(service.RepairError):
        service.create_run(req([bad]))


def test_duplicates_rejected(workspace):
    with pytest.raises(service.RepairError, match="unique"):
        service.create_run(req(["app.py", "app.py"]))


def test_preexisting_edit_rejected_before_authorization(workspace):
    run = service.create_run(req())
    (workspace / "src" / "task_store.py").write_text("print('other editor')\n")
    with pytest.raises(service.RepairError, match="changed"):
        asyncio.run(service.authorize(run["id"], run["fingerprint"], True))
    assert database.get(run["id"])["status"] == "awaiting_approval"


def test_wrong_fingerprint_rejected(workspace):
    run = service.create_run(req())
    with pytest.raises(service.RepairError, match="scope changed|Approved scope"):
        asyncio.run(service.authorize(run["id"], "0" * 64, True))
    assert database.get(run["id"])["status"] == "awaiting_approval"


def test_authorization_requires_explicit_approval(workspace):
    run = service.create_run(req())
    with pytest.raises(service.RepairError, match="approval"):
        asyncio.run(service.authorize(run["id"], run["fingerprint"], False))


def test_fenced_code_parser():
    assert service._strip_fence("```python\ndef foo():\n    return 2\n```") == "def foo():\n    return 2\n"


def test_choose_error_file(workspace):
    run = service.create_run(req(["app.py", "src/task_store.py"]))
    name = service._choose_file(run, "ImportError from src/task_store.py", set())
    assert name == "src/task_store.py"


def test_list_filters_tests_and_secrets(workspace):
    found = service.list_paths("Stage12Demo")["files"]
    assert "app.py" in found
    assert "src/task_store.py" in found
    assert "tests/test_task_store.py" not in found
    assert ".env" not in found


def test_run_verifies_without_modifying_sources(workspace, monkeypatch):
    async def fake_pytest(run):
        return {"status": "completed", "exit_code": 0, "output": "3 passed"}
    monkeypatch.setattr(service, "_run_pytest", fake_pytest)
    run = service.create_run(req())
    asyncio.run(service._execute(run["id"]))
    done = database.get(run["id"])
    assert done["status"] == "verified"
    assert done["edits"] == []
    assert done["checks"][0]["status"] == "completed"


def test_two_repairs_and_then_verified(workspace, monkeypatch):
    outcomes = iter([
        ("failed", 1, "FAILED src/task_store.py"),
        ("failed", 1, "FAILED app.py"),
        ("completed", 0, "3 passed"),
    ])
    async def fake_pytest(run):
        status, exit_code, output = next(outcomes)
        return {"status": status, "exit_code": exit_code, "output": output}
    async def fake_generate(run, path, log):
        if path == "src/task_store.py":
            return "def add(a, b):\n    return a + b\n"
        return "from src.task_store import add\nprint(add(2, 3))\n# repaired\n"
    monkeypatch.setattr(service, "_run_pytest", fake_pytest)
    monkeypatch.setattr(service, "_generate", fake_generate)
    run = service.create_run(req(["src/task_store.py", "app.py"]))
    asyncio.run(service._execute(run["id"]))
    done = database.get(run["id"])
    assert done["status"] == "verified"
    assert done["attempts"] == 2
    assert len(done["checks"]) == 3
    assert all(edit["backup"] for edit in done["edits"])
    assert (workspace / "src" / "task_store.py").read_text().find("return a + b") > 0
    assert (workspace / "tests" / "test_task_store.py").read_text().startswith("def test_a")


def test_budget_stops_after_two_repairs(workspace, monkeypatch):
    async def bad_pytest(run):
        return {"status": "failed", "exit_code": 1, "output": "FAILED src/task_store.py"}
    count = 0
    async def fresh_code(run, path, log):
        nonlocal count
        count += 1
        return f"def add(a,b):\n    return a+b+{count}\n"
    monkeypatch.setattr(service, "_run_pytest", bad_pytest)
    monkeypatch.setattr(service, "_generate", fresh_code)
    run = service.create_run(req())
    asyncio.run(service._execute(run["id"]))
    done = database.get(run["id"])
    assert done["status"] == "needs_review"
    assert done["attempts"] == 2
    assert len(done["checks"]) == 3


def test_exit_five_collects_no_tests_no_changes(workspace, monkeypatch):
    async def no_tests(run):
        return {"status": "failed", "exit_code": 5, "output": "no tests ran"}
    monkeypatch.setattr(service, "_run_pytest", no_tests)
    run = service.create_run(req())
    asyncio.run(service._execute(run["id"]))
    done = database.get(run["id"])
    assert done["status"] == "needs_review"
    assert done["attempts"] == 0


def test_cancel_before_start_writes_nothing(workspace):
    run = service.create_run(req())
    result = asyncio.run(service.cancel(run["id"]))
    assert result["status"] == "cancelled"
    assert "a-b" in (workspace / "src" / "task_store.py").read_text()


def test_running_after_restart_is_interrupted(workspace):
    run = service.create_run(req())
    row = database.get(run["id"])
    row["status"] = "running"
    database.save(row)
    result = service.get_run(run["id"])
    assert result["status"] == "interrupted"


def test_http_endpoints_and_one_time_scope(workspace, monkeypatch):
    async def fake_run(run):
        return {"status": "completed", "exit_code": 0, "output": "ok"}
    monkeypatch.setattr(service, "_run_pytest", fake_run)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/repair/projects").status_code == 200
        assert client.get("/repair/files/Stage12Demo").status_code == 200
        result = client.post("/repair/runs", json=req().model_dump())
        assert result.status_code == 200
        run = result.json()
        approved = client.post(f"/repair/runs/{run['id']}/authorize", json={
            "fingerprint": run["fingerprint"], "scope_acknowledged": True,
        })
        assert approved.status_code == 200
        again = client.post(f"/repair/runs/{run['id']}/authorize", json={
            "fingerprint": run["fingerprint"], "scope_acknowledged": True,
        })
        assert again.status_code == 409
        assert client.get(f"/repair/runs/{run['id']}").status_code == 200


def test_no_change_generated_not_applied(workspace, monkeypatch):
    async def bad_pytest(run):
        return {"status": "failed", "exit_code": 1, "output": "AssertionError"}
    async def unchanged(run, path, log):
        return "def add(a,b):\n    return a-b\n"
    monkeypatch.setattr(service, "_run_pytest", bad_pytest)
    monkeypatch.setattr(service, "_generate", unchanged)
    run = service.create_run(req())
    asyncio.run(service._execute(run["id"]))
    row = database.get(run["id"])
    assert row["status"] == "needs_review"
    assert row["edits"] == []


def test_source_not_mutable_when_error_log_mentions_test_file(workspace):
    run = service.create_run(req(["src/task_store.py"]))
    assert service._choose_file(run, "tests/test_task_store.py: failure", set()) == "src/task_store.py"


def test_nested_test_dirs_are_protected(workspace):
    nested = workspace / "src" / "tests"
    nested.mkdir()
    (nested / "helpers.py").write_text("print('test helper')\n")
    with pytest.raises(service.RepairError):
        service.create_run(req(["src/tests/helpers.py"]))


def test_model_plain_text_retry_and_json_wrapper(workspace, monkeypatch):
    import sys
    from types import SimpleNamespace
    seen = []

    class DummyResponse:
        def __init__(self, content): self.content = content
        def raise_for_status(self): return None
        def json(self): return {"message": {"content": self.content}}

    class DummyClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, url, json):
            seen.append(json["messages"][0]["content"])
            if len(seen) == 1:
                return DummyResponse("Not actual Python: :-)")
            return DummyResponse('{"content":"def add(a, b):\\n    return a + b\\n"}')

    monkeypatch.setattr(service.httpx, "AsyncClient", DummyClient)
    monkeypatch.setitem(sys.modules, "app.agents.service", SimpleNamespace(_MODEL_LOCK=asyncio.Lock()))
    run = service.create_run(req())
    code = asyncio.run(service._generate(run, "src/task_store.py", "FAILED assert 3 == -1"))
    assert "return a + b" in code
    assert len(seen) == 2
    assert "previous response" in seen[1]
    assert "return a-b" in (workspace / "src" / "task_store.py").read_text()
