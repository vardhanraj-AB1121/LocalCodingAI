"""Tests do not need Ollama, ChromaDB, or the user's projects."""
import pytest
from pathlib import Path

from app.repository import config
from app.repository.scanner import scan_project, chunks_for
from app.repository.indexer import index_project, load_manifest
from app.repository.search import search_project
from app.repository.rag import repository_context
from app.repository.symbols import extract_symbols


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    root.mkdir()
    repo = root / "example"
    repo.mkdir()
    (repo / "main.py").write_text("def authenticate_user(name):\n    return name == 'guest'\n", encoding="utf-8")
    (repo / ".env").write_text("TOP_SECRET=123", encoding="utf-8")
    (repo / "node_modules").mkdir()
    (repo / "node_modules" / "insecure.py").write_text("SECRET=123", encoding="utf-8")
    monkeypatch.setattr(config, "WORKSPACES", root)
    monkeypatch.setattr(config, "INDEX_ROOT", tmp_path / "indexes")
    # Imported constants are resolved when modules load; patch the consumers too.
    from app.repository import scanner, indexer
    monkeypatch.setattr(scanner, "WORKSPACES", root)
    monkeypatch.setattr(indexer, "INDEX_ROOT", tmp_path / "indexes")
    return repo


def test_scanner_excludes_secrets_and_dependencies(project):
    files, stats = scan_project("example")
    assert [f.path for f in files] == ["main.py"]
    assert stats["files"] if "files" in stats else not stats["truncated"]
    assert chunks_for(files[0])


def test_reject_path_traversal(project):
    with pytest.raises(ValueError):
        scan_project("../example")
    with pytest.raises(ValueError):
        scan_project("missing")


def test_index_and_retrieve_keyword(project):
    report = index_project("example")
    assert report["files"] == 1
    assert report["semantic_ready"] is False
    assert load_manifest("example")["chunks"]
    result = search_project("example", "authenticate_user")
    assert result["results"]
    context, sources = repository_context("example", "authenticate_user")
    assert "main.py" in context
    assert sources
    assert search_project("example", "Where is authentication implemented?")["results"]
    assert "TOP_SECRET" not in context


def test_symbol_extraction_optional(project):
    files, _ = scan_project("example")
    symbols = extract_symbols(files[0])
    assert isinstance(symbols, list)
    if symbols:
        assert symbols[0]["name"] == "authenticate_user"


def test_missing_index_fails(project):
    with pytest.raises(ValueError, match="not indexed"):
        load_manifest("example")


def test_rest_api_index_search(project):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.repository.routes import router
    application = FastAPI()
    application.include_router(router)
    client = TestClient(application)
    assert client.get("/repository/projects").json() == {"projects": ["example"]}
    result = client.post("/repository/index", json={"project": "example", "semantic": False})
    assert result.status_code == 200, result.text
    found = client.post("/repository/search", json={"project": "example", "query": "authenticate_user"})
    assert found.status_code == 200 and found.json()["results"]


def test_repository_stream_uses_citations_without_running_tools(project, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.repository import routes
    index_project("example")

    class FakeModel:
        async def stream_chat(self, messages):
            assert "Repository evidence" in messages[0]["content"]
            yield '{"type":"token","content":"Found in app.py"}\n'
            yield '{"type":"done","generated_tokens":4,"tokens_per_second":10}\n'

    monkeypatch.setattr(routes, "OllamaClient", FakeModel)
    monkeypatch.setattr(routes, "preference_messages", lambda: [])
    application = FastAPI()
    application.include_router(routes.router)
    client = TestClient(application)
    response = client.post("/repository/chat/stream", json={
        "project": "example", "messages": [{"role": "user", "content": "Locate authenticate_user"}]
    })
    assert response.status_code == 200
    assert '"type": "sources"' in response.text
    assert 'Found in app.py' in response.text
