"""Benchmark local Ollama models on reproducible, isolated Python coding tasks."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from stage10.docker_runner import run_tests
except ImportError:  # direct script execution
    from docker_runner import run_tests

ROOT = Path(__file__).resolve().parent
MODEL_NAME = "qwen2.5-coder:3b"
DEFAULT_CASES = ROOT / "benchmarks" / "python_tasks.jsonl"
SYSTEM_PROMPT = ("You are a Python coding assistant. Return only complete Python source code, "
                 "without explanations or Markdown. No external dependencies.")
MODEL_PATTERN = re.compile(r"^[a-zA-Z0-9_./:\-]{1,128}$")


def extract_code(response: str) -> str:
    match = re.search(r"```(?:python|py)?\s*\n(.*?)```", response, re.I | re.S)
    return (match.group(1) if match else response).strip() + "\n"


def load_cases(path: Path) -> list[dict]:
    cases: list[dict] = []
    ids: set[str] = set()
    for index, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        item = json.loads(raw)
        if not isinstance(item, dict) or any(
            not isinstance(item.get(key), str) or not item[key].strip()
            for key in ("id", "prompt", "tests")
        ):
            raise ValueError(f"Invalid case on line {index}")
        if item["id"] in ids:
            raise ValueError(f"Duplicate case id: {item['id']}")
        ids.add(item["id"])
        cases.append(item)
    if not cases:
        raise ValueError("Benchmark must contain at least one case")
    return cases


def ollama_chat(model: str, prompt: str, *, base_url: str = "http://127.0.0.1:11434", timeout: int = 240) -> dict:
    if not MODEL_PATTERN.fullmatch(model):
        raise ValueError("Invalid local model name")
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": prompt}],
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 512, "seed": 42},
        "keep_alive": "30s"
    }
    address = base_url.rstrip("/")
    if address not in ("http://127.0.0.1:11434", "http://localhost:11434"):
        raise ValueError("Evaluation is restricted to the local Ollama endpoint")
    request = urllib.request.Request(address + "/api/chat",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"},
            method="POST")
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        result = json.load(reply)
    elapsed = time.perf_counter() - started
    text = result.get("message", {}).get("content", "")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Ollama returned an empty or invalid answer")
    return {"content": text, "elapsed_seconds": round(elapsed, 3),
            "eval_count": result.get("eval_count", 0),
            "eval_duration_ns": result.get("eval_duration", 0)}


def evaluate_case(item: dict, *, model: str, syntax_only: bool = False,
                  inference=ollama_chat, runner=run_tests) -> dict:
    record = {"id": item["id"], "status": "infrastructure_error", "passed": False}
    try:
        response = inference(model, item["prompt"])
        code = extract_code(response["content"])
        record["elapsed_seconds"] = response.get("elapsed_seconds", 0)
        count = response.get("eval_count", 0)
        duration = response.get("eval_duration_ns", 0)
        record["tokens_per_second"] = round(count / (duration / 1e9), 2) if duration else 0
        record["generated_tokens"] = count
        try:
            compile(code, "<generated>", "exec")  # Parse only; does not run code.
        except SyntaxError as exc:
            record.update({"status": "syntax_error", "details": str(exc)})
            return record
        if syntax_only:
            record.update({"status": "syntax_only", "details": "Syntax valid; behavior NOT tested"})
        else:
            check = runner(code, item["tests"])
            record.update({"status": check["status"], "passed": check["passed"],
                           "details": check["output"]})
    except (urllib.error.URLError, TimeoutError, ValueError, OSError, KeyError) as exc:
        record.update({"status": "infrastructure_error", "details": str(exc)})
    return record


def summarize(records: list[dict], syntax_only: bool) -> dict:
    total = len(records)
    valid = sum(r["status"] in {"passed", "failed", "syntax_error", "timeout"} for r in records)
    passed = sum(bool(r.get("passed")) for r in records)
    speeds = [r["tokens_per_second"] for r in records if r.get("tokens_per_second", 0) > 0]
    return {"total": total, "valid_behavior_checks": valid,
            "passed": passed, "pass_rate": round(passed / valid, 4) if valid else None,
            "infrastructure_errors": sum(r["status"] == "infrastructure_error" for r in records),
            "mean_output_tokens_per_second": round(sum(speeds) / len(speeds), 2) if speeds else None,
            "complete": valid == total and not syntax_only,
            "note": "Syntax-only runs are NOT correctness evaluations" if syntax_only else
                    "Pass rate uses only valid behavioral checks; inspect incomplete runs."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL_NAME)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--syntax-only", action="store_true", help="Do not run tests; scores are unverified")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not MODEL_PATTERN.fullmatch(args.model):
        parser.error("Invalid model name")
    cases = load_cases(args.cases)
    if args.limit:
        if args.limit < 0:
            parser.error("--limit must be positive")
        cases = cases[:args.limit]
    records = []
    for i, item in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {item['id']} ({args.model})", flush=True)
        record = evaluate_case(item, model=args.model, syntax_only=args.syntax_only)
        print(f"  -> {record['status']}", flush=True)
        records.append(record)
    result = {"format_version": 1, "model": args.model,
              "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "cases_file": str(args.cases), "results": records,
              "summary": summarize(records, args.syntax_only)}
    output = ROOT / "results"
    output.mkdir(parents=True, exist_ok=True)
    filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", args.model)
    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output / f"{filename}_{timestamp}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    print(f"Saved: {path}")
    return 0 if result["summary"]["complete"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
