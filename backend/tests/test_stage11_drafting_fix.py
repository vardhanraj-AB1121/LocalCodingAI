"""Regression tests for the Stage 11 structured drafting retry.

Does not call Ollama or Docker, and does not write to a real workspace.
"""
from __future__ import annotations

import asyncio

import pytest

from app.builder import database, service
from app.builder.schemas import CreateRequest
from app.filetools import config as filecfg


@pytest.fixture
def builder_env(tmp_path, monkeypatch):
    workspaces = tmp_path / "workspaces"
    project = workspaces / "Stage11Test"
    project.mkdir(parents=True)
    monkeypatch.setattr(filecfg, "WORKSPACES", workspaces)
    monkeypatch.setattr(database, "DB", tmp_path / "builder.db")
    return project


def _model_plan_then_bad(monkeypatch, bad_response):
    async def fake_json(system, user, tokens):
        if "FILE MANIFEST" in system:
            return {"summary": "One small file", "files": [
                {"path": "app.py", "operation": "create", "purpose": "Entry point"}
            ]}
        return bad_response
    monkeypatch.setattr(service, "_ask_json", fake_json)


def _new_run():
    return asyncio.run(service.create_run(CreateRequest(
        project="Stage11Test", instruction="Build a basic Python hello world app",
        test_preset="python_syntax", test_target="app.py"
    )))


def test_wrong_json_shape_triggers_one_retry(builder_env, monkeypatch):
    _model_plan_then_bad(monkeypatch, {"code": "print('bad field')"})
    calls = []

    async def retry(path, purpose, instruction, prior, manifest):
        calls.append(path)
        return {"content": "print('fixed')\n"}

    monkeypatch.setattr(service, "_retry_structured_draft", retry)
    run = _new_run()
    drafted = asyncio.run(service.draft_next(run["id"]))
    assert drafted["status"] == "awaiting_approval"
    assert drafted["files"][0]["content"] == "print('fixed')\n"
    assert calls == ["app.py"]
    assert not (builder_env / "app.py").exists()


def test_empty_retry_remains_safe(builder_env, monkeypatch):
    _model_plan_then_bad(monkeypatch, {"content": ""})

    async def retry(*args):
        return {"content": ""}

    monkeypatch.setattr(service, "_retry_structured_draft", retry)
    run = _new_run()
    with pytest.raises(service.BuilderError, match="one retry"):
        asyncio.run(service.draft_next(run["id"]))
    assert database.get(run["id"])["drafted"] == 0
    assert not (builder_env / "app.py").exists()


def test_invalid_json_error_triggers_retry(builder_env, monkeypatch):
    async def bad_json(system, user, tokens):
        if "FILE MANIFEST" in system:
            return {"summary":"Example", "files":[{"path":"app.py", "operation":"create", "purpose":"Main entry"}]}
        raise ValueError("Model did not return valid JSON")
    async def retry(*args):
        return {"content":"print(123)\n"}
    monkeypatch.setattr(service, "_ask_json", bad_json)
    monkeypatch.setattr(service, "_retry_structured_draft", retry)
    run = _new_run()
    drafted = asyncio.run(service.draft_next(run["id"]))
    assert drafted["drafted"] == 1
    assert not (builder_env / "app.py").exists()
