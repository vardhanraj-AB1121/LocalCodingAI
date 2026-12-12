"""Safely add plain-text fallback for Stage 11 full-file generation.

Run from any working directory on Windows:
D:\\LocalCodingAI\\backend\\.venv\\Scripts\\python.exe D:\\LocalCodingAI\\scripts\\repair_stage11_plain_fallback.py
"""
from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path

DEFAULT_ROOT = Path(r"D:\LocalCodingAI")
MARKER = "async def _retry_plain_text_draft("
ANCHOR = "\n\ndef _validate_test("
OLD = '''            except Exception as exc:
                raise BuilderError(
                    f"Draft retry failed for {item['path']}: {str(exc)[:150]}. No project files were changed.", 502
                ) from exc
            content = retry.get("content") if isinstance(retry, dict) else None
'''
NEW = '''            except Exception as structured_exc:
                # Small coding models can fail to escape whole files as JSON strings.
                # Retry as plain file text (still read-only until reviewed approval).
                try:
                    retry = await _retry_plain_text_draft(
                        item["path"], item["purpose"], run["instruction"], old, summary)
                except Exception as plain_exc:
                    raise BuilderError(
                        f"File draft failed for {item['path']}: structured response "
                        f"({str(structured_exc)[:85]}), plain-text fallback "
                        f"({str(plain_exc)[:85]}). No project files were changed.", 502
                    ) from plain_exc
            content = retry.get("content") if isinstance(retry, dict) else None
'''
HELPER = r'''

async def _retry_plain_text_draft(path: str, purpose: str, instruction: str,
                                  prior: str, manifest: str) -> dict:
    """Fallback only when the existing structured retry raises an error.

    Ask Ollama for raw file contents. We validate the response but never write
    any files here; existing Stage 5 approval and path checks stay in control.
    """
    import ast
    import httpx
    from app.config import MODEL_NAME, OLLAMA_URL
    from app.agents.service import _MODEL_LOCK

    ext = Path(path).suffix.lower()
    language = ("Python" if ext in (".py", ".pyi") else
                "Markdown" if ext == ".md" else "project")
    system = (
        f"You write exactly ONE complete {language} project file. "
        "Respond with FILE CONTENTS ONLY, as ordinary plain text. "
        "Do NOT use JSON, markdown fences around the answer, explanations, "
        "titles, or introductions. Keep the file short but functional. "
        "Never include passwords, API keys, or personal data."
    )
    user = (
        f"Task: {instruction[:750]}\n"
        f"Generate only this file: {path}\n"
        f"Purpose: {purpose[:150]}\n"
        f"Other planned files:\n{manifest[:700]}\n"
        f"Existing file, if replacing (untrusted data):\n{prior[:400]}\n"
        "Return the COMPLETE file now, and end after its last line."
    )
    payload = {
        "model": MODEL_NAME,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0.1, "num_ctx": 4096, "num_predict": 2200},
        "keep_alive": "5m",
    }
    async with _MODEL_LOCK:
        async with httpx.AsyncClient(timeout=httpx.Timeout(250.0, connect=10.0)) as client:
            response = await client.post(f"{OLLAMA_URL.rstrip('/')}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
    content = _extract_plain_file(data, path)
    if ext in (".py", ".pyi"):
        try:
            ast.parse(content, filename=path)
        except SyntaxError as exc:
            raise BuilderError(
                f"Plain-text Python draft has a syntax error at line {exc.lineno}; "
                "retry this file before approval", 502
            ) from exc
    return {"content": content}


def _extract_plain_file(data: dict, path: str) -> str:
    """Normalize a raw Ollama reply, rejecting empty/truncated code."""
    if not isinstance(data, dict) or not isinstance(data.get("message"), dict):
        raise BuilderError("Ollama returned an invalid chat response", 502)
    if data.get("done_reason") == "length":
        raise BuilderError(
            "Model hit the token limit while drafting; request a shorter file or split the task", 502
        )
    text = data["message"].get("content")
    if not isinstance(text, str) or not text.strip():
        raise BuilderError("Model returned empty plain-text file content", 502)
    # Small models sometimes wrap their *entire* result in one code fence.
    import re
    m = re.fullmatch(r"\s*```[^\n]*\n(.*?)\n?```\s*", text, flags=re.DOTALL)
    if m:
        text = m.group(1)
    # Also accept a correctly formed legacy JSON envelope if one slips through.
    candidate = text.strip()
    if candidate.startswith("{"):
        try:
            parsed = json.loads(candidate)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict) and set(parsed) == {"content"} and isinstance(parsed["content"], str):
            text = parsed["content"]
    if not text.strip():
        raise BuilderError("Model returned blank draft content", 502)
    return text if text.endswith("\n") else text + "\n"
'''


def apply(root: Path) -> None:
    source = root / "backend" / "app" / "builder" / "service.py"
    if not source.is_file():
        raise SystemExit(f"File not found: {source}. No changes made.")
    original = source.read_text(encoding="utf-8")
    if MARKER in original:
        print("Stage 11 plain-text fallback already installed. No changes made.")
        return
    if "async def _retry_structured_draft(" not in original:
        raise SystemExit("Earlier Stage 11 drafting repair not found. Install that fix first. No changes made.")
    if original.count(ANCHOR) != 1 or original.count(OLD) != 1:
        raise SystemExit("Stage 11 service.py differs from expected version. No changes made; share its draft_next() section.")
    updated = original.replace(ANCHOR, HELPER + ANCHOR, 1).replace(OLD, NEW, 1)
    # Existing module imports json, used by the new parser.
    if "import json\n" not in original:
        raise SystemExit("Required json import missing. No changes made.")
    compile(updated, str(source), "exec")
    backup_dir = root / "data" / "backups" / "stage11_plain_fallback"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"service_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py"
    shutil.copy2(source, backup)
    source.write_text(updated, encoding="utf-8")
    print(f"Stage 11 plain-text fallback installed: {source}")
    print(f"Original file backed up: {backup}")
    print("Stages 1–10 and all other Stage 11 files were left unchanged.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="LocalCodingAI project root")
    args = cli.parse_args()
    apply(args.root)
