"""Stage 6 tests. Temporary workspace only; no Ollama, npm, or user projects."""
import os
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.filetools import config as fc
from app.terminal import config, service
from app.terminal.routes import router


@pytest.fixture
def terminal(tmp_path, monkeypatch):
    home = tmp_path / "workspaces"
    project = home / "sample"
    project.mkdir(parents=True)
    (project / "ok.py").write_bytes(b"print('LOCALAI_TERMINAL_OK')\n")
    (project / ".env").write_text("SECRET=never-read", encoding="utf-8")
    monkeypatch.setattr(fc, "WORKSPACES", home)
    monkeypatch.setattr(config, "LOG_ROOT", tmp_path / "logs")
    with service._lock:
        service._pending.clear()
        service._jobs.clear()
        service._cancel.clear()
        service._processes.clear()
        service._running_id = None
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        yield project, client
    # All tests wait until background jobs finish before returning.


def _preview(client, preset="python_syntax", target="ok.py", project="sample"):
    return client.post("/terminal/preview", json={"project": project, "preset": preset, "target": target})


def _wait(client, job_id, timeout=7):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = client.get(f"/terminal/jobs/{job_id}")
        assert result.status_code == 200
        data = result.json()
        if data["status"] not in {"running", "queued"}:
            return data
        time.sleep(0.04)
    raise AssertionError("Job did not finish in test time")


def test_projects_and_presets(terminal):
    _, client = terminal
    assert client.get("/terminal/projects").json() == {"projects": ["sample"]}
    response = client.get("/terminal/presets/sample")
    assert response.status_code == 200
    assert any(x["id"] == "python_run" for x in response.json()["presets"])


def test_preview_does_not_execute(terminal):
    project, client = terminal
    response = _preview(client)
    assert response.status_code == 200
    assert "python" in response.json()["command"]
    assert not list(project.rglob("*.pyc"))
    assert client.get("/terminal/jobs").json() == {"jobs": []}


def test_run_approved_file_and_persist_output(terminal):
    _, client = terminal
    token = _preview(client, "python_run").json()["token"]
    started = client.post("/terminal/apply", json={"token": token})
    assert started.status_code == 200, started.text
    job_id = started.json()["id"]
    result = _wait(client, job_id)
    assert result["status"] == "completed", result
    assert "LOCALAI_TERMINAL_OK" in result["output"]
    assert result["exit_code"] == 0
    assert (config.LOG_ROOT / f"{job_id}.json").exists()
    assert client.get("/terminal/jobs", params={"project":"sample"}).status_code == 200
    assert client.post("/terminal/apply", json={"token": token}).status_code == 404


def test_syntax_error_is_reported(terminal):
    project, client = terminal
    (project / "broken.py").write_bytes(b"def invalid(:\n pass\n")
    token = _preview(client, target="broken.py").json()["token"]
    job_id = client.post("/terminal/apply", json={"token": token}).json()["id"]
    result = _wait(client, job_id)
    assert result["status"] == "failed", result
    assert "SyntaxError" in result["output"]


@pytest.mark.parametrize("target", ["../outside.py", ".env", "../../secret.py", "D:/outside.py", "node_modules/main.py"])
def test_reject_unsafe_targets(terminal, target):
    _, client = terminal
    assert _preview(client, target=target).status_code in {400, 404}


def test_target_required_and_preset_allowlist(terminal):
    _, client = terminal
    assert _preview(client, target="").status_code == 400
    assert _preview(client, preset="powershell", target="").status_code == 422


def test_stale_preview_rejected(terminal):
    project, client = terminal
    token = _preview(client).json()["token"]
    (project / "ok.py").write_text("print('changed')\n", encoding="utf-8")
    assert client.post("/terminal/apply", json={"token": token}).status_code == 409


def test_invalid_token_and_job_id(terminal):
    _, client = terminal
    assert client.post("/terminal/apply", json={"token": "x" * 40}).status_code == 404
    assert client.get("/terminal/jobs/../../file").status_code in {400, 404}
    assert client.get("/terminal/jobs/invalid").status_code == 400


def test_expired_preview_rejected(terminal, monkeypatch):
    _, client = terminal
    token = _preview(client).json()["token"]
    monkeypatch.setattr(service.time, "monotonic", lambda: 10**20)
    assert client.post("/terminal/apply", json={"token": token}).status_code == 410


def test_missing_npm_script_rejected(terminal):
    project, client = terminal
    (project / "package.json").write_text('{"scripts":{"lint":"echo ok"}}', encoding="utf-8")
    assert _preview(client, "npm_test", target="").status_code == 422


def test_read_only_source_path_symlink_rejected(terminal, tmp_path):
    project, client = terminal
    outside = tmp_path / "outside.py"
    outside.write_text("print('outside')", encoding="utf-8")
    try:
        (project / "link.py").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Windows symlinks require Developer Mode or elevated privileges")
    assert _preview(client, target="link.py").status_code == 400


def test_nonexistent_project_rejected(terminal):
    _, client = terminal
    assert _preview(client, project="missing").status_code == 404


def test_no_job_cancellation_for_unknown_id(terminal):
    _, client = terminal
    assert client.post("/terminal/jobs/" + "b" * 32 + "/cancel").status_code == 409


def test_diagnose_missing_log_does_not_call_ollama(terminal):
    _, client = terminal
    response = client.post("/terminal/jobs/" + "a" * 32 + "/diagnose")
    assert response.status_code == 404


def test_cancel_running_job(terminal):
    project, client = terminal
    (project / "slow.py").write_bytes(b"import time\nprint('starting', flush=True)\ntime.sleep(20)\n")
    token = _preview(client, preset="python_run", target="slow.py").json()["token"]
    job_id = client.post("/terminal/apply", json={"token": token}).json()["id"]
    response = client.post(f"/terminal/jobs/{job_id}/cancel")
    assert response.status_code == 200
    result = _wait(client, job_id, timeout=9)
    assert result["status"] == "cancelled", result


def test_timeout_kills_task(terminal, monkeypatch):
    project, client = terminal
    (project / "slow.py").write_bytes(b"import time\ntime.sleep(20)\n")
    monkeypatch.setattr(config, "MAX_RUN_SECONDS", 1)
    token = _preview(client, preset="python_run", target="slow.py").json()["token"]
    job_id = client.post("/terminal/apply", json={"token": token}).json()["id"]
    result = _wait(client, job_id, timeout=8)
    assert result["status"] == "timeout", result
    assert "time limit" in result["summary"]


def test_log_survives_memory_clear(terminal):
    _, client = terminal
    token = _preview(client, preset="python_run").json()["token"]
    job_id = client.post("/terminal/apply", json={"token": token}).json()["id"]
    assert _wait(client, job_id)["status"] == "completed"
    with service._lock:
        service._jobs.clear()
    saved = client.get(f"/terminal/jobs/{job_id}").json()
    assert saved["status"] == "completed"
    assert "LOCALAI_TERMINAL_OK" in saved["output"]


def test_no_arbitrary_command_or_argument_injection(terminal):
    _, client = terminal
    assert _preview(client, target="ok.py && echo UNSAFE").status_code == 400
    assert _preview(client, preset="npm_build", target="; rm -rf .").status_code == 400


def test_environment_excludes_api_keys(terminal, monkeypatch):
    project, client = terminal
    monkeypatch.setenv("SUPER_SECRET_FAKE_API_KEY", "must-not-expose")
    (project / "env_check.py").write_bytes(
        b"import os\nprint('SAFE' if not os.getenv('SUPER_SECRET_FAKE_API_KEY') else 'UNSAFE')\n"
    )
    token = _preview(client, preset="python_run", target="env_check.py").json()["token"]
    job_id = client.post("/terminal/apply", json={"token": token}).json()["id"]
    result = _wait(client, job_id)
    assert result["status"] == "completed"
    assert "SAFE" in result["output"] and "UNSAFE" not in result["output"]
