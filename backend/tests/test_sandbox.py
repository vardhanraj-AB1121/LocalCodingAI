"""No Docker daemon required: unit tests verify stage 7 authorization and flags."""
from pathlib import Path
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.filetools import config as pathcfg
from app.sandbox import config as cfg, service
from app.sandbox.routes import router


@pytest.fixture()
def isolated(tmp_path, monkeypatch):
    workspace = tmp_path / "workspaces"
    workspace.mkdir()
    root = workspace / "demo"
    root.mkdir()
    (root / "hello.py").write_bytes(b"print('safe sandbox')\n")
    (root / "main.js").write_bytes(b"console.log('ok')\n")
    (root / "Hello.java").write_bytes(b'public class Hello { public static void main(String[] args) { System.out.println("ok"); }}\n')
    (root / "package.json").write_text('{"scripts":{"test":"node main.js","build":"node main.js"}}', encoding="utf-8")
    (root / ".env").write_text("SECRET_API_KEY=abc", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "lib.js").write_text("bad", encoding="utf-8")
    monkeypatch.setattr(pathcfg, "WORKSPACES", workspace)
    monkeypatch.setattr(cfg, "RUNS", tmp_path / "logs")
    monkeypatch.setattr(cfg, "STAGING", tmp_path / "staging")
    monkeypatch.setattr(service, "_ACTIVE", None)
    service._PENDING.clear()
    service._JOBS.clear()
    service._CANCEL.clear()
    yield root
    service._PENDING.clear()
    service._JOBS.clear()
    service._CANCEL.clear()


def test_inventory_excludes_secrets_dependencies(isolated):
    manifest = service._inventory("demo")
    names = {item["relative"] for item in manifest["entries"]}
    assert "hello.py" in names
    assert "main.js" in names
    assert ".env" not in names
    assert "node_modules/lib.js" not in names


def test_snapshot_is_separate_filtered_copy(isolated, tmp_path):
    manifest = service._inventory("demo")
    destination = tmp_path / "copy"
    service._snapshot("demo", manifest, destination)
    assert (destination / "hello.py").read_bytes() == b"print('safe sandbox')\n"
    assert not (destination / ".env").exists()
    assert not (destination / "node_modules").exists()


def test_reject_unsafe_target(isolated):
    for target in ["../outside.py", "..\\outside.py", "D:/secret.py", ".env"]:
        with pytest.raises(cfg.SandboxError):
            service.preview("demo", "python_run", target)


def test_reject_invalid_preset(isolated):
    with pytest.raises(cfg.SandboxError):
        service.preview("demo", "shell", "hello.py")


def test_target_extension_validation(isolated):
    with pytest.raises(cfg.SandboxError):
        service.preview("demo", "python_run", "main.js")
    with pytest.raises(cfg.SandboxError):
        service.preview("demo", "node_run", "hello.py")


def test_no_target_for_pytest(isolated):
    with pytest.raises(cfg.SandboxError):
        service.preview("demo", "pytest", "hello.py")


def test_python_preview_does_not_run(isolated, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Preview must not invoke Docker")
    monkeypatch.setattr(service.subprocess, "run", forbidden)
    result = service.preview("demo", "python_run", "hello.py")
    assert result["token"]
    assert result["image"] == cfg.PYTHON_IMAGE
    assert "source_files" in result


def test_stale_preview_rejected(isolated):
    token = service.preview("demo", "python_run", "hello.py")["token"]
    (isolated / "hello.py").write_text("print('different')\n", encoding="utf-8")
    with pytest.raises(cfg.SandboxError, match="changed"):
        service.apply(token)


def test_tokens_are_one_time_even_if_docker_unavailable(isolated, monkeypatch):
    token = service.preview("demo", "python_run", "hello.py")["token"]
    def unavailable(*args):
        raise cfg.SandboxError("Docker not installed", 503)
    monkeypatch.setattr(service, "_check_docker", unavailable)
    with pytest.raises(cfg.SandboxError, match="Docker"):
        service.apply(token)
    with pytest.raises(cfg.SandboxError, match="already used"):
        service.apply(token)


def test_restricted_command_flags(isolated, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_docker", lambda: "docker")
    spec = service._spec("demo", "python_run", "hello.py")
    command = service._command(spec, tmp_path / "snapshot", "localai-stage7-123")
    text = " ".join(command)
    for flag in ["--network none", "--read-only", "--cap-drop ALL", "no-new-privileges:true", "--user 65534:65534", "--memory 768m", "--cpus 1.5", "--pull=never", "/workspace,readonly"]:
        assert flag in text
    assert "--privileged" not in command
    assert "--gpus" not in command
    assert "docker.sock" not in text
    assert "/workspace/hello.py" in command


def test_node_and_java_commands(isolated):
    assert service._spec("demo", "node_run", "main.js")["argv"][-1] == "/workspace/main.js"
    assert service._spec("demo", "java_run", "Hello.java")["argv"][-1] == "/workspace/Hello.java"
    assert service._spec("demo", "npm_build", "")["argv"][:3] == ["npm", "run", "build"]


def test_api_projects_preview_and_protected_routes(isolated):
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    assert client.get("/sandbox/projects").json()["projects"] == ["demo"]
    assert client.get("/sandbox/presets/demo").status_code == 200
    result = client.post("/sandbox/preview", json={"project": "demo", "preset": "python_run", "target": "hello.py"})
    assert result.status_code == 200
    assert result.json()["source_files"] >= 1
    invalid = client.post("/sandbox/preview", json={"project": "demo", "preset": "python_run", "target": "../../etc/passwd"})
    assert invalid.status_code in (400, 422)


def test_oversized_file_fails_closed(isolated):
    (isolated / "huge.py").write_bytes(b"x" * (cfg.MAX_SINGLE_FILE + 1))
    with pytest.raises(cfg.SandboxError, match="512 KB"):
        service.preview("demo", "pytest", "")


def test_health_without_docker(isolated, monkeypatch):
    monkeypatch.setattr(service, "_docker", lambda: (_ for _ in ()).throw(cfg.SandboxError("missing")))
    assert service.health()["docker_ready"] is False


def test_log_id_rejected(isolated):
    with pytest.raises(cfg.SandboxError):
        service.job_detail("../../other")


def test_expired_preview_rejected(isolated):
    token = service.preview("demo", "python_run", "hello.py")["token"]
    service._PENDING[token]["expires"] = -1
    with pytest.raises(cfg.SandboxError, match="expired"):
        service.apply(token)


def test_cancel_sets_event_for_active_job(isolated):
    import threading
    job_id = "a" * 32
    service._JOBS[job_id] = {"id": job_id, "status": "running"}
    event = threading.Event()
    service._CANCEL[job_id] = event
    assert service.cancel_job(job_id)["cancel_requested"] is True
    assert event.is_set()


def test_symlink_source_is_never_snapshotted(isolated, tmp_path):
    external = tmp_path / "outside.py"
    external.write_text("print('outside')", encoding="utf-8")
    link = isolated / "linked.py"
    try:
        link.symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted on this machine")
    names = {entry["relative"] for entry in service._inventory("demo")["entries"]}
    assert "linked.py" not in names
