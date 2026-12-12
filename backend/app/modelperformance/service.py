"""Stage 14 metrics and reproducible *performance-only* Ollama benchmarks.

- Only preapproved prompts and fixed Ollama options can run.
- No terminal commands from users; fixed GPU inventory command only.
- No project source, generated source, prompts, or responses are persisted.
- Does not change OLLAMA_* environment, global Ollama config, or other stages.
- Sequential benchmarks use a process-local lock (no parallel tests in one worker).
"""
from __future__ import annotations

import asyncio
import math
import re
import subprocess
import time
from urllib.parse import urlparse

import httpx
from app.config import MODEL_NAME, OLLAMA_URL

from . import storage
from .schemas import BenchmarkRequest

# Explicitly conservative for the user's RTX 3050 Laptop GPU with 4 GiB VRAM.
PROFILES = {
    "fast": {"num_ctx": 2048, "num_predict": 128, "temperature": 0, "seed": 42},
    "balanced": {"num_ctx": 4096, "num_predict": 192, "temperature": 0, "seed": 42},
    "extended": {"num_ctx": 6144, "num_predict": 256, "temperature": 0, "seed": 42},
}
FIXED_PROMPT = (
    "In Python, implement a function called clamp(value, low, high) that returns value "
    "bounded inclusively between low and high. Return Python code only, no Markdown. "
    "The function must handle integers and floats."
)
SYSTEM_PROMPT = "You are a concise Python coding assistant. Return valid Python code only."
_BENCHMARK_LOCK = asyncio.Lock()
_GPU_LINE = re.compile(r"^\s*(.*?)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*$")


class PerformanceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def local_ollama_url(url: str | None = None) -> str:
    """Do not allow Stage 14 to reach cloud or LAN inference endpoints."""
    base = (OLLAMA_URL if url is None else url).strip().rstrip("/")
    parsed = urlparse(base)
    if (parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1")
            or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
            or not parsed.port):
        raise PerformanceError("Stage 14 requires a local HTTP Ollama URL such as http://127.0.0.1:11434", 400)
    return base


def gpu_status() -> dict:
    """Optional fixed-query NVIDIA diagnostics; never run user-supplied shell input."""
    args = ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu",
            "--format=csv,noheader,nounits"]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=5,
                                check=False, shell=False)
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "reason": "nvidia-smi not accessible to FastAPI"}
    if result.returncode:
        return {"available": False, "reason": "NVIDIA driver did not return GPU metrics"}
    devices = []
    for line in result.stdout.splitlines():
        match = _GPU_LINE.match(line)
        if not match:
            continue
        name, total, used, util = match.groups()
        devices.append({"name": name, "total_mib": int(total), "used_mib": int(used),
                        "free_mib": max(0, int(total)-int(used)), "utilization_percent": int(util)})
    return {"available": bool(devices), "devices": devices,
            **({} if devices else {"reason": "Unexpected NVIDIA GPU output"})}


def _first_gpu_used_mib(status: dict) -> int | None:
    devices = status.get("devices")
    return devices[0].get("used_mib") if isinstance(devices, list) and devices else None


def _model_loaded(ps: object, model: str) -> dict | None:
    if not isinstance(ps, dict) or not isinstance(ps.get("models"), list):
        return None
    for item in ps["models"]:
        if isinstance(item, dict) and (item.get("name") == model or item.get("model") == model):
            return {"name": model,
                    "size_vram_mib": round(item.get("size_vram", 0) / (1024 ** 2), 1)
                    if isinstance(item.get("size_vram"), (int, float)) else None,
                    "context_length": item.get("context_length")}
    return None


async def diagnostics() -> dict:
    gpu = gpu_status()
    model = MODEL_NAME
    try:
        base = local_ollama_url()
        async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=3), trust_env=False) as client:
            tags_response, ps_response = await asyncio.gather(
                client.get(f"{base}/api/tags"), client.get(f"{base}/api/ps"))
            tags_response.raise_for_status()
            ps_response.raise_for_status()
            tags = tags_response.json()
            ps = ps_response.json()
        available = bool(isinstance(tags, dict) and isinstance(tags.get("models"), list)
                         and any(isinstance(item, dict) and (item.get("name") == model or item.get("model") == model)
                                 for item in tags["models"]))
        return {"ollama_connected": True, "configured_model": model, "model_installed": available,
                "loaded_model": _model_loaded(ps, model), "gpu": gpu,
                "profiles": {key: {"num_ctx": v["num_ctx"], "num_predict": v["num_predict"]}
                             for key, v in PROFILES.items()},
                "note": "nvidia-smi usage covers other GPU processes too. size_vram is Ollama's loaded-model estimate."}
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        return {"ollama_connected": False, "configured_model": model,
                "model_installed": False, "loaded_model": None, "gpu": gpu,
                "profiles": {key: {"num_ctx": v["num_ctx"], "num_predict": v["num_predict"]}
                             for key, v in PROFILES.items()},
                "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def _number(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return 0.0
    return float(raw) if math.isfinite(raw) and raw >= 0 else 0.0


async def benchmark(request: BenchmarkRequest) -> dict:
    if _BENCHMARK_LOCK.locked():
        raise PerformanceError("Another benchmark is running; finish it before starting a new one", 409)
    async with _BENCHMARK_LOCK:
        base = local_ollama_url()
        opts = PROFILES[request.profile]
        before = gpu_status()
        result_runs: list[dict] = []
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=6), trust_env=False) as client:
                for _ in range(request.repeats):
                    payload = {"model": MODEL_NAME,
                               "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                            {"role": "user", "content": FIXED_PROMPT}],
                               "stream": False, "keep_alive": "3m", "options": opts}
                    started = time.perf_counter()
                    response = await client.post(f"{base}/api/chat", json=payload)
                    duration = time.perf_counter() - started
                    response.raise_for_status()
                    body = response.json()
                    content = body.get("message", {}).get("content") if isinstance(body.get("message"), dict) else None
                    tokens = _number(body.get("eval_count"))
                    elapsed_ns = _number(body.get("eval_duration"))
                    if not isinstance(content, str) or not content.strip() or tokens <= 0 or elapsed_ns <= 0:
                        raise PerformanceError("Ollama returned incomplete benchmark metrics or an empty answer", 502)
                    result_runs.append({"wall_seconds": round(duration, 3),
                                        "output_tokens": int(tokens),
                                        "prompt_tokens": int(_number(body.get("prompt_eval_count"))),
                                        "output_tokens_per_second": round(tokens / (elapsed_ns / 1e9), 2),
                                        "load_seconds": round(_number(body.get("load_duration")) / 1e9, 3)})
        except (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPStatusError,
                httpx.RemoteProtocolError, ValueError, TypeError) as exc:
            raise PerformanceError(f"Local Ollama benchmark failed: {type(exc).__name__}: {str(exc)[:180]}", 502) from exc
        after = gpu_status()
        result = {
            "model": MODEL_NAME, "profile": request.profile, "repeats": request.repeats,
            "context_tokens": opts["num_ctx"], "max_output_tokens": opts["num_predict"],
            "mean_wall_seconds": round(sum(x["wall_seconds"] for x in result_runs)/len(result_runs), 3),
            "mean_output_tokens_per_second": round(sum(x["output_tokens_per_second"] for x in result_runs)/len(result_runs), 2),
            "mean_first_run_load_seconds": result_runs[0]["load_seconds"],
            "output_tokens": sum(x["output_tokens"] for x in result_runs),
            "prompt_tokens": sum(x["prompt_tokens"] for x in result_runs),
            "gpu_before_mib": _first_gpu_used_mib(before),
            "gpu_after_mib": _first_gpu_used_mib(after),
            "runs": result_runs,
            "note": "Speed-only benchmark; does not execute or validate generated code. Larger context may use more VRAM."
        }
        saved = storage.save(result)
        return {**result, "id": saved["id"], "created_at": saved["created_at"]}


def benchmark_history() -> dict:
    return {"history": storage.history(25)}
