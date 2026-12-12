"""Regression checks for Stage 11 plain-file fallback. Offline; no Docker needed."""
from __future__ import annotations

import asyncio
import pytest

from app.builder import database, service
from app.builder.schemas import CreateRequest
from app.filetools import config as filecfg


@pytest.fixture
def demo(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    project = root / "Stage11Test"
    project.mkdir(parents=True)
    monkeypatch.setattr(filecfg, "WORKSPACES", root)
    monkeypatch.setattr(database, "DB", tmp_path / "builder.db")
    return project


def test_readme_plain_text_after_invalid_structured_reply(demo, monkeypatch):
    async def model_json(system, user, tokens):
        if "FILE MANIFEST" in system:
            return {"summary": "README", "files": [{
                "path": "README.md", "operation": "create", "purpose": "Explain how to use the project"
            }, {
                "path": "app.py", "operation": "create", "purpose": "Python entry point"
            }]}
        return {"wrong_key": "not content"}

    async def bad_structured(*args):
        raise service.BuilderError("The retry produced invalid structured JSON", 502)

    async def raw_fallback(path, purpose, instruction, old, summary):
        assert path == "README.md"
        return {"content": "# Task manager\n\nRun `python app.py`.\n"}

    monkeypatch.setattr(service, "_ask_json", model_json)
    monkeypatch.setattr(service, "_retry_structured_draft", bad_structured)
    monkeypatch.setattr(service, "_retry_plain_text_draft", raw_fallback)

    run = asyncio.run(service.create_run(CreateRequest(
        project="Stage11Test", instruction="Create a small Python task manager",
        test_preset="python_syntax", test_target="app.py"
    )))
    drafted = asyncio.run(service.draft_next(run["id"]))
    assert drafted["drafted"] == 1
    assert drafted["status"] == "drafting"
    assert drafted["files"][0]["content"].startswith("# Task manager")
    assert not (demo / "README.md").exists()


def test_extract_plain_markdown_fence():
    response = {"message": {"content": "```markdown\n# Title\nBody\n```"}, "done_reason": "stop"}
    assert service._extract_plain_file(response, "README.md") == "# Title\nBody\n"


def test_extract_plain_python_code_fence():
    response = {"message": {"content": "```python\nprint('hello')\n```"}, "done_reason": "stop"}
    assert service._extract_plain_file(response, "app.py") == "print('hello')\n"


def test_extract_legacy_json_content():
    response = {"message": {"content": '{"content": "print(123)\\n"}'}, "done_reason": "stop"}
    assert service._extract_plain_file(response, "app.py") == "print(123)\n"


def test_reject_empty_plain_content():
    with pytest.raises(service.BuilderError, match="empty"):
        service._extract_plain_file({"message": {"content": "  "}}, "README.md")


def test_reject_truncated_reply():
    with pytest.raises(service.BuilderError, match="token limit"):
        service._extract_plain_file({"message": {"content": "# partial"}, "done_reason": "length"}, "README.md")
