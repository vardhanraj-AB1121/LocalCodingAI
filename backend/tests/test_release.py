"""Stage 15 non-hardware checks; no real GPU, Docker or Ollama required."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.release import routes, service


def test_local_http_accepts_loopback():
    assert service.local_http_url("http://127.0.0.1:11434")
    assert service.local_http_url("http://localhost:11434/")
    assert service.local_http_url("http://[::1]:11434")


@pytest.mark.parametrize("url", ["https://localhost:11434", "http://8.8.8.8:11434",
                              "http://other.example:11434", "http://localhost:11434/api/tags",
                              "http://u:p@localhost:11434", "http://localhost:11434/?token=a",
                              "http://localhost:bad", "file:///etc/passwd", "http://127.0.0.1"])
def test_nonlocal_and_noncanonical_urls_rejected(url):
    assert not service.local_http_url(url)


def test_all_feature_paths_scoped():
    assert len(service.FEATURES) == 11
    assert all(f["api"].startswith("/") and f["ui"].startswith("/") for f in service.FEATURES)
    assert all(f["api"] != "/" for f in service.FEATURES)


def test_route_presence_without_false_success():
    app = FastAPI()
    app.include_router(routes.router)
    registered = service._route_status(app)
    assert len(registered) == 11
    assert not any(x["registered"] for x in registered)
    # Route namespace and inner endpoint are checked here; the separate
    # test_readonly_route verifies the complete /control/report HTTP path.
    assert routes.router.prefix == "/control"
    assert any(getattr(x, "name", None) == "control_report" for x in routes.router.routes)


def test_security_workspace_and_env(tmp_path):
    (tmp_path / "workspaces").mkdir()
    (tmp_path / ".gitignore").write_text(".env*\n", encoding="utf-8")
    checks = service.security_checks(tmp_path, "http://127.0.0.1:11434",
                                     backend_url="http://127.0.0.1:8000")
    state = {x["id"]: x["status"] for x in checks}
    assert state["workspace"] == "pass"
    assert state["ollama_url"] == "pass"
    assert state["env"] == "pass"
    assert state["binding"] == "manual"


def test_nonlocal_security_warns_or_fails(tmp_path):
    checks = service.security_checks(tmp_path, "http://192.168.1.4:11434",
                                     backend_url="http://remote:8000")
    state = {x["id"]: x["status"] for x in checks}
    assert state["ollama_url"] == "fail"
    assert state["backend_url"] == "warn"
    assert state["workspace"] == "warn"


def test_fixed_docker_command(monkeypatch):
    calls = []
    def fake(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="linux\n")
    monkeypatch.setattr(service.subprocess, "run", fake)
    assert service._docker_status()["available"]
    assert calls[0][0] == ["docker", "info", "--format", "{{.OSType}}"]
    assert calls[0][1]["shell"] is False


def test_docker_missing_is_reported(monkeypatch):
    monkeypatch.setattr(service.subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError()))
    assert not service._docker_status()["available"]


def test_no_remote_ollama_request(monkeypatch):
    def disallow(*a, **kw):
        raise AssertionError("Unexpected network")
    monkeypatch.setattr(service.httpx, "AsyncClient", disallow)
    result = asyncio.run(service._ollama_status("http://remote.test:11434", "qwen2.5-coder:3b"))
    assert not result["connected"]


def test_ollama_tags_local_with_proxy_disabled(monkeypatch):
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"models": [{"name": "qwen2.5-coder:3b"}]}
    class Client:
        def __init__(self, *args, **kwargs): assert kwargs.get("trust_env") is False
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url):
            assert url == "http://127.0.0.1:11434/api/tags"
            return Response()
    monkeypatch.setattr(service.httpx, "AsyncClient", Client)
    result = asyncio.run(service._ollama_status("http://127.0.0.1:11434", "qwen2.5-coder:3b"))
    assert result["model_installed"]


def test_report_not_marked_fully_safe(monkeypatch, tmp_path):
    (tmp_path / "workspaces").mkdir()
    async def fake_ollama(*args): return {"connected": True, "model_installed": True, "detail": "OK"}
    monkeypatch.setattr(service, "_ollama_status", fake_ollama)
    monkeypatch.setattr(service, "_docker_status", lambda: {"available": True, "detail": "OK"})
    data = asyncio.run(service.report(FastAPI(), root=tmp_path,
                                      ollama_url="http://127.0.0.1:11434", model="qwen2.5-coder:3b"))
    assert data["summary"]["manual"] >= 2
    assert data["summary"]["warn"] >= 1  # Missing routes and no .env ignore rule
    assert data["stage"] == 15
    assert data["limits"]


def _load_script(name: str):
    path = Path(__file__).resolve().parents[2] / "scripts" / name
    spec = importlib.util.spec_from_file_location("stage15_script_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_installer_is_idempotent_and_backups(tmp_path, monkeypatch):
    installer = _load_script("install_stage15.py")
    backend = tmp_path / "backend" / "app"
    (backend / "release").mkdir(parents=True)
    (backend / "release" / "routes.py").write_text("ok", encoding="utf-8")
    base = ("from app.modelperformance.routes import router as performance_router\n"
            "app.include_router(performance_router)\n")
    (backend / "main.py").write_text(base, encoding="utf-8")
    monkeypatch.setattr(installer, "ROOT", tmp_path)
    monkeypatch.setattr(installer, "MAIN", backend / "main.py")
    monkeypatch.setattr(installer, "ROUTES", backend / "release" / "routes.py")
    installer.install()
    assert (backend / "main.py").read_text().count(installer.NEW_MOUNT) == 1
    assert len(list((tmp_path / "data" / "backups" / "stage15").glob("main_*.bak"))) == 1
    installer.install()
    assert len(list((tmp_path / "data" / "backups" / "stage15").glob("main_*.bak"))) == 1


def test_installer_missing_anchor_preserves_main(tmp_path, monkeypatch):
    installer = _load_script("install_stage15.py")
    backend = tmp_path / "backend" / "app"
    (backend / "release").mkdir(parents=True)
    (backend / "release" / "routes.py").write_text("ok", encoding="utf-8")
    (backend / "main.py").write_text("hello = True\n", encoding="utf-8")
    monkeypatch.setattr(installer, "ROOT", tmp_path)
    monkeypatch.setattr(installer, "MAIN", backend / "main.py")
    monkeypatch.setattr(installer, "ROUTES", backend / "release" / "routes.py")
    with pytest.raises(SystemExit): installer.install()
    assert (backend / "main.py").read_text() == "hello = True\n"


def test_sqlite_backup_persists_and_excludes_env(tmp_path):
    backup = _load_script("backup_stage15.py")
    folder = tmp_path / "data" / "sqlite"
    folder.mkdir(parents=True)
    db = folder / "memory.db"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE notes (message TEXT)")
        connection.execute("INSERT INTO notes VALUES ('remember me')")
    (tmp_path / ".env").write_text("SECRET=avoid", encoding="utf-8")
    output = backup.create_backup(tmp_path)
    assert output.is_file()
    with zipfile.ZipFile(output) as z:
        assert "sqlite/memory.db" in z.namelist()
        assert "manifest.json" in z.namelist()
        assert not any("env" in name for name in z.namelist())
        assert "remember me" in z.read("sqlite/memory.db").decode("latin1")


def test_sqlite_backup_missing_db_is_safe(tmp_path):
    backup = _load_script("backup_stage15.py")
    with pytest.raises(RuntimeError): backup.create_backup(tmp_path)


def test_readonly_route(monkeypatch):
    async def report_fake(app): return {"stage": 15, "checks": [], "features": []}
    monkeypatch.setattr(routes, "report", report_fake)
    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as client:
        result = client.get("/control/report")
        assert result.status_code == 200
        assert result.json()["stage"] == 15
        assert client.post("/control/report").status_code == 405
