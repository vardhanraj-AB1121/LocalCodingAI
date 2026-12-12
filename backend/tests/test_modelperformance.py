"""Stage 14 non-hardware regression tests (no GPU/Ollama needed)."""
import asyncio
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.modelperformance import routes, schemas, service, storage


def test_profile_bounds():
    assert service.PROFILES["fast"]["num_ctx"] == 2048
    assert service.PROFILES["balanced"]["num_ctx"] == 4096
    assert service.PROFILES["extended"]["num_ctx"] == 6144
    assert service.PROFILES["fast"]["num_predict"] <= 256


@pytest.mark.parametrize("input_value", [0, 4, -3, 99])
def test_repeats_rejected(input_value):
    with pytest.raises(ValidationError):
        schemas.BenchmarkRequest(profile="fast", repeats=input_value)


def test_profile_rejected():
    with pytest.raises(ValidationError):
        schemas.BenchmarkRequest(profile="custom", repeats=2)


@pytest.mark.parametrize("address", ["https://localhost:11434", "http://10.1.1.8:11434",
     "http://example.com:11434", "http://localhost:11434/other", "http://user:pass@localhost:11434",
     "http://127.0.0.1:11434/?token=abc"])
def test_remote_or_noncanonical_ollama_urls_rejected(address):
    with pytest.raises(service.PerformanceError):
        service.local_ollama_url(address)


def test_local_ollama_urls_allowed():
    assert service.local_ollama_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert service.local_ollama_url("http://localhost:11434") == "http://localhost:11434"


def test_gpu_unavailable(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError()
    monkeypatch.setattr(service.subprocess, "run", missing)
    assert service.gpu_status()["available"] is False


def test_gpu_parse(monkeypatch):
    class Result:
        returncode = 0
        stdout = "NVIDIA GeForce RTX 3050 Laptop GPU, 4096, 1100, 33\n"
    monkeypatch.setattr(service.subprocess, "run", lambda *a, **k: Result())
    gpu = service.gpu_status()
    assert gpu["available"] is True
    assert gpu["devices"][0]["free_mib"] == 2996
    assert gpu["devices"][0]["name"].startswith("NVIDIA")


def test_loaded_model_vram():
    data = {"models": [{"name": "qwen2.5-coder:3b", "size_vram": 1073741824, "context_length": 4096}]}
    assert service._model_loaded(data, "qwen2.5-coder:3b")["size_vram_mib"] == 1024.0
    assert service._model_loaded(data, "other") is None


class FakeResponse:
    status_code = 200
    def __init__(self, data): self.data = data
    def raise_for_status(self): pass
    def json(self): return self.data


class FakeClient:
    calls = []
    response_count = 0
    def __init__(self, *a, **kw):
        assert kw.get("trust_env") is False
    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass
    async def get(self, url):
        assert url.startswith("http://127.0.0.1:11434/api/")
        if url.endswith("/api/tags"):
            return FakeResponse({"models": [{"name": "qwen2.5-coder:3b"}]})
        return FakeResponse({"models": [{"name": "qwen2.5-coder:3b", "size_vram": 2 * 1024**3}]})
    async def post(self, url, json):
        assert url == "http://127.0.0.1:11434/api/chat"
        assert json["model"] == "qwen2.5-coder:3b"
        assert json["keep_alive"] == "3m"
        assert json["stream"] is False
        assert json["messages"][1]["content"] == service.FIXED_PROMPT
        self.calls.append(json)
        self.response_count += 1
        return FakeResponse({"message": {"content": "def clamp(v,l,h): return max(l,min(v,h))"},
                             "eval_count": 80, "eval_duration": 1_000_000_000,
                             "prompt_eval_count": 30, "load_duration": 200_000_000})


def fake_setup(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "MODEL_NAME", "qwen2.5-coder:3b")
    monkeypatch.setattr(service, "OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(service, "gpu_status", lambda: {"available": False})
    monkeypatch.setattr(service.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(storage, "DB", tmp_path / "benchmark.db")
    FakeClient.calls = []
    FakeClient.response_count = 0


def test_diagnostics_connects_locally(monkeypatch, tmp_path):
    fake_setup(monkeypatch, tmp_path)
    d = asyncio.run(service.diagnostics())
    assert d["ollama_connected"] and d["model_installed"]
    assert d["loaded_model"]["size_vram_mib"] == 2048


def test_benchmark_uses_fixed_prompts_and_records_only_metrics(monkeypatch, tmp_path):
    fake_setup(monkeypatch, tmp_path)
    run = asyncio.run(service.benchmark(schemas.BenchmarkRequest(profile="balanced", repeats=2)))
    assert len(FakeClient.calls) == 2
    assert all(c["options"]["num_ctx"] == 4096 for c in FakeClient.calls)
    assert run["mean_output_tokens_per_second"] == 80
    assert run["output_tokens"] == 160
    assert len(storage.history()) == 1
    raw = storage.DB.read_bytes()
    assert b"implement a function called clamp" not in raw
    assert b"def clamp" not in raw
    assert b"qwen2.5-coder:3b" in raw


def test_database_survives_reopen(monkeypatch, tmp_path):
    fake_setup(monkeypatch, tmp_path)
    asyncio.run(service.benchmark(schemas.BenchmarkRequest(profile="fast", repeats=1)))
    assert storage.history()[0]["profile"] == "fast"
    assert storage.history()[0]["repeats"] == 1


def test_incomplete_model_output_is_failure_and_not_persisted(monkeypatch, tmp_path):
    fake_setup(monkeypatch, tmp_path)
    async def broken(self, url, json):
        return FakeResponse({"message": {"content": ""}, "eval_count": 0, "eval_duration": 0})
    monkeypatch.setattr(FakeClient, "post", broken)
    with pytest.raises(service.PerformanceError):
        asyncio.run(service.benchmark(schemas.BenchmarkRequest(profile="fast", repeats=1)))
    assert storage.history() == []


def test_api_input_validation_and_health(monkeypatch, tmp_path):
    fake_setup(monkeypatch, tmp_path)
    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as client:
        assert client.post("/performance/benchmark", json={"profile": "bad"}).status_code == 422
        assert client.post("/performance/benchmark", json={"profile": "fast", "repeats": 9}).status_code == 422
        assert client.get("/performance/health").json()["ollama_connected"] is True
        assert client.get("/performance/history").json() == {"history": []}
        output = client.post("/performance/benchmark", json={"profile": "fast", "repeats": 1})
        assert output.status_code == 200
        assert output.json()["id"] > 0


def test_installer_is_repeatable_and_backs_up(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / "scripts" / "install_stage14.py"
    # The source script is under D:\LocalCodingAI\scripts after extraction.
    assert script.is_file()
    spec = importlib.util.spec_from_file_location("stage14_install_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    root = tmp_path
    main = root / "backend" / "app" / "main.py"
    routes_file = root / "backend" / "app" / "modelperformance" / "routes.py"
    main.parent.mkdir(parents=True)
    routes_file.parent.mkdir(parents=True)
    routes_file.write_text("# routes", encoding="utf-8")
    main.write_text(module.ANCHOR_IMPORT + "\n" + module.ANCHOR_MOUNT + "\n", encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(module, "MAIN", main)
    monkeypatch.setattr(module, "ROUTES", routes_file)
    module.install()
    once = main.read_text(encoding="utf-8")
    assert once.count(module.NEW_IMPORT) == 1
    assert once.count(module.NEW_MOUNT) == 1
    backups = list((root / "data" / "backups" / "stage14").glob("*.bak"))
    assert len(backups) == 1
    module.install()
    assert main.read_text(encoding="utf-8") == once
    assert len(list((root / "data" / "backups" / "stage14").glob("*.bak"))) == 1
