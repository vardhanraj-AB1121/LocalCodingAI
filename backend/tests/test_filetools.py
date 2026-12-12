"""Isolated Stage 5 tests: no Ollama, ChromaDB, network or user data needed."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.filetools import config, service
from app.filetools.routes import router


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    workspaces = tmp_path / "workspaces"
    project = workspaces / "example"
    project.mkdir(parents=True)
    (project / "main.py").write_bytes(b"print('old')\n")
    (project / ".env").write_text("SECRET=do-not-read", encoding="utf-8")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "index.js").write_text("secret=1", encoding="utf-8")
    monkeypatch.setattr(config, "WORKSPACES", workspaces)
    monkeypatch.setattr(config, "BACKUP_ROOT", tmp_path / "file_backups")
    service._pending.clear()
    application = FastAPI()
    application.include_router(router)
    client = TestClient(application)
    return project, client


def preview(client, project="example", path="main.py", operation="replace", content="print('new')\n"):
    return client.post("/files/preview", json={
        "project": project, "path": path, "operation": operation, "content": content
    })


def apply(client, token):
    return client.post("/files/apply", json={"token": token})


def test_projects_and_tree_hide_sensitive_paths(workspace):
    project, client = workspace
    assert client.get("/files/projects").json() == {"projects": ["example"]}
    response = client.get("/files/tree/example")
    assert response.status_code == 200
    assert [e["name"] for e in response.json()["entries"]] == ["main.py"]


def test_read_text_and_sha(workspace):
    _, client = workspace
    result = client.get("/files/read/example", params={"path": "main.py"})
    assert result.status_code == 200
    assert result.json()["content"] == "print('old')\n"
    assert len(result.json()["sha256"]) == 64


@pytest.mark.parametrize("path", ["../outside.py", "a/../../main.py", "/etc/passwd", "D:/secret.py", "..\\main.py", ".env", "node_modules/index.js", "missing/.env"])
def test_reject_unsafe_paths(workspace, path):
    _, client = workspace
    assert client.get("/files/read/example", params={"path": path}).status_code in {400, 404}


def test_prepare_does_not_write_until_apply(workspace):
    project, client = workspace
    response = preview(client)
    assert response.status_code == 200, response.text
    assert "-print('old')" in response.json()["diff"]
    assert "print('old')" in (project / "main.py").read_text()
    done = apply(client, response.json()["token"])
    assert done.status_code == 200, done.text
    assert (project / "main.py").read_text() == "print('new')\n"
    backup = Path(done.json()["backup"])
    assert backup.read_text() == "print('old')\n"
    assert backup.with_suffix(".json").is_file()


def test_reject_stale_preview(workspace):
    project, client = workspace
    token = preview(client).json()["token"]
    (project / "main.py").write_text("external edit", encoding="utf-8")
    result = apply(client, token)
    assert result.status_code == 409
    assert (project / "main.py").read_text() == "external edit"


def test_previews_are_single_use(workspace):
    _, client = workspace
    token = preview(client).json()["token"]
    assert apply(client, token).status_code == 200
    assert apply(client, token).status_code == 404


def test_create_file_and_mkdir(workspace):
    project, client = workspace
    folder = preview(client, path="src", operation="mkdir", content="")
    assert folder.status_code == 200
    assert not (project / "src").exists()
    assert apply(client, folder.json()["token"]).status_code == 200
    new = preview(client, path="src/hello.py", operation="create", content="print('hello')\n")
    assert new.status_code == 200, new.text
    assert apply(client, new.json()["token"]).status_code == 200
    assert (project / "src" / "hello.py").read_text() == "print('hello')\n"


def test_delete_creates_backup(workspace):
    project, client = workspace
    response = preview(client, operation="delete", content="")
    assert response.status_code == 200
    assert (project / "main.py").exists()
    result = apply(client, response.json()["token"])
    assert result.status_code == 200
    assert not (project / "main.py").exists()
    assert Path(result.json()["backup"]).read_text() == "print('old')\n"


def test_existing_destination_cannot_be_overwritten_by_create(workspace):
    _, client = workspace
    assert preview(client, operation="create").status_code == 409


def test_missing_file_cannot_be_replaced_or_deleted(workspace):
    _, client = workspace
    assert preview(client, path="missing.py").status_code == 404
    assert preview(client, path="missing.py", operation="delete", content="").status_code == 404


def test_reject_symlink_escape(workspace, tmp_path):
    project, client = workspace
    outside = tmp_path / "outside.py"
    outside.write_text("top secret", encoding="utf-8")
    try:
        (project / "link.py").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation requires extra Windows privileges")
    assert client.get("/files/read/example", params={"path": "link.py"}).status_code == 400
    assert preview(client, path="link.py", operation="replace").status_code == 400
    assert outside.read_text() == "top secret"


def test_reject_binary_and_large_files(workspace):
    project, client = workspace
    (project / "bin.py").write_bytes(b"ok\x00no")
    assert client.get("/files/read/example", params={"path": "bin.py"}).status_code == 400
    (project / "big.py").write_bytes(b"a" * (config.MAX_FILE_BYTES + 1))
    assert client.get("/files/read/example", params={"path": "big.py"}).status_code == 413


def test_invalid_token_no_changes(workspace):
    project, client = workspace
    result = apply(client, "x" * 40)
    assert result.status_code == 404
    assert (project / "main.py").read_text() == "print('old')\n"


def test_expired_token_no_changes(workspace, monkeypatch):
    project, client = workspace
    token = preview(client).json()["token"]
    monkeypatch.setattr(service.time, "monotonic", lambda: 10**20)
    assert apply(client, token).status_code == 410
    assert (project / "main.py").read_text() == "print('old')\n"


def test_no_change_rejected(workspace):
    _, client = workspace
    assert preview(client, content="print('old')\n").status_code == 400
