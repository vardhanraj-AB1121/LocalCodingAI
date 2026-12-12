# LocalCodingAI — Stage 10: Coding-Agent Reliability (NO FINE-TUNING)

**Root:** `D:\LocalCodingAI`
**Hardware:** Dell G15, i5-12500H, 16 GB RAM, RTX 3050 4 GB.
**Goal:** Evaluate and improve the *actual coding-agent workflow* in Stages 1–9. No model training, no weights, no CUDA setup, no changes to the working application.

## What is implemented

- **Readiness check:** checks Ollama, chat backend, SQLite memory, repository, file tools, terminal, Docker sandbox, Stage 8 agent, and Stage 9 autopilot.
- **Coding benchmark:** asks your existing Qwen2.5-Coder model to generate Python solutions and executes trusted behavioral tests in an isolated Docker container.
- **Stage 9 audit:** reads the existing SQLite run history in *read-only* mode, counting successful verifications, attempts needing review, cancellations, and durations. No source code or instructions are exported.
- **Plan-only smoke test:** optionally requests a real Stage 9 plan, but cannot authorize edits or commands. You review and approve from the existing `/autopilot` page.
- **Comparison and reporting:** saves local JSON/HTML reports so you can measure whether changes improve results.
- **Old fine-tuning cleanup:** removes only *unchanged, known files* from the earlier Stage 10 archive if you already extracted them. User edits, data, output weights, and any Stage 1–9 file are preserved.

**This does not claim that Qwen 3B can reliably build a complete production application from one instruction.** Stage 9 still has its existing three-file plan and two-repair limits. These checks identify weaknesses so we can improve the actual agent rather than train a model without evidence.

## Folder structure (Stage 10 only)

```text
D:\LocalCodingAI\
├── backend\                         (UNCHANGED)
├── frontend\                        (UNCHANGED)
├── workspaces\                      (UNCHANGED)
├── data\                            (UNCHANGED)
├── stage10\                         (NEW/UPDATED)
│   ├── __init__.py
│   ├── healthcheck.py               (read-only service readiness)
│   ├── agent_audit.py               (read-only Stage 9 success/error metrics)
│   ├── agent_smoke.py               (optional plan-only Stage 9 trial)
│   ├── evaluate.py                  (code correctness benchmark)
│   ├── docker_runner.py             (restricted code execution)
│   ├── compare.py                   (compare two benchmark runs)
│   ├── report.py                    (render HTML)
│   ├── benchmarks\python_tasks.jsonl
│   ├── tests\test_stage10.py
│   └── results\                    (generated evaluation reports)
├── scripts\cleanup_stage10_training.py
└── docs\Stage10_Implementation_Guide.md
```

## Step 1 — Install

1. Stop Next.js/FastAPI briefly if they are running. Do not stop or delete Ollama or Docker.
2. Extract the **revised** `LocalCodingAI_Stage10_No_FineTuning.zip` into `D:\LocalCodingAI`.
3. The ZIP contains **no old Stage 1–9 source files** and does not install additional Python packages.
4. If the earlier Stage 10 package was extracted, preview cleanup:

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe .\scripts\cleanup_stage10_training.py
```

This prints which obsolete training files are byte-for-byte identical to the earlier Stage 10 distribution. To remove only those original files:

```powershell
.\backend\.venv\Scripts\python.exe .\scripts\cleanup_stage10_training.py --apply
```

**Do not manually delete `stage10\outputs` or `stage10\datasets` if they contain your own data.** The cleanup script deliberately leaves them untouched.

## Step 2 — Run fast tests (no Docker needed)

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe -m unittest discover -s stage10\tests -v
```

Expected for this revision: **19 tests passed.** Run the existing suite too, if desired:

```powershell
cd D:\LocalCodingAI\backend
.\.venv\Scripts\python.exe -m pytest -q
```

The first suite tests the *Stage 10 helpers*, not real model accuracy. A Windows test run is still required.

## Step 3 — Start the existing services

Start Ollama and Docker Desktop as usual. Start backend and frontend in separate terminals:

```powershell
cd D:\LocalCodingAI\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd D:\LocalCodingAI\frontend
npm run dev
```

Keep both terminals running. Confirm `docker info --format '{{.OSType}}'` prints `linux`.

## Step 4 — Check every stage is connected

In a third terminal:

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe -m stage10.healthcheck --save
```

Expected: each of the eight components reports **OK**. The read-only report is stored at `stage10\results\readiness.json`.

If a stage shows **FAIL**, check its backend endpoint, Docker status, or Ollama installation before proceeding. Readiness does not prove generated code is correct.

## Step 5 — Measure coding correctness (real Ollama + Docker)

Before running, confirm the Stage 7 Python image exists:

```powershell
docker image inspect localcodingai-python:stage7
```

If the image is missing, rebuild it using the existing Stage 7 Dockerfile:

```powershell
cd D:\LocalCodingAI
docker build -t localcodingai-python:stage7 -f .\docker\stage7\Dockerfile.python .\docker\stage7
```

Now benchmark your **existing** model, without changing or training it:

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe -m stage10.evaluate --model qwen2.5-coder:3b
```

The six demo tasks are smoke tests, not a statistical measure of complex application-building performance. Each generated solution is tested in a Docker container with disabled network, limited CPU and RAM, non-root user and read-only source. Docker reduces but does not eliminate risk.

Results are saved as JSON to `stage10\results`.

## Step 6 — Build an HTML report

```powershell
cd D:\LocalCodingAI
$report = Get-ChildItem .\stage10\results\qwen2.5-coder*.json |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
.\backend\.venv\Scripts\python.exe -m stage10.report $report.FullName
Start-Process ($report.FullName -replace '\.json$', '.html')
```

This shows pass/fail, error details, generation speed, and missing infrastructure checks.

## Step 7 — Audit your real Stage 9 autonomous runs

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe -m stage10.agent_audit --save
```

The script opens `data\sqlite\autopilot_runs.db` **read-only**. It does not delete or change your conversations or edit any project files.

Metrics help identify failures, but a successful *syntax check* alone does not prove functionality.

## Step 8 — Optionally smoke-test a new coding task (plan only)

Create a **disposable** workspace under `D:\LocalCodingAI\workspaces` (if it doesn't already exist):

```powershell
New-Item -ItemType Directory -Force D:\LocalCodingAI\workspaces\Stage10Demo
```

Submit a plan (does not authorize writes or tests):

```powershell
cd D:\LocalCodingAI
.\backend\.venv\Scripts\python.exe -m stage10.agent_smoke --project Stage10Demo
```

Then open `http://127.0.0.1:3000/autopilot`, review the plan/diff and **only authorize** after verifying it. Run Python syntax check then a behavior test as appropriate. The Stage 9 workflow applies the existing bounded repair loop after approval.

## Step 9 — Regression checklist for the original goal

- [ ] Requirement → architecture/task plan works.
- [ ] The model can create a small project inside an authorized workspace.
- [ ] Existing project functions and classes can be located through the repository tool.
- [ ] Changes are reviewed, scoped, and backed up.
- [ ] Sandbox tests run without unrestricted host commands.
- [ ] Failed tests trigger repair attempts (bounded).
- [ ] Conversation preferences and task history persist after restart.
- [ ] Existing Chat, Repository, Files, Terminal, Sandbox, Agent, Autopilot pages still work.
- [ ] Original model is kept unchanged.

**Suggested next improvement:** after reviewing benchmark and audit results, expand the agent's planning, functional testing, dependency management and multi-step project continuation. Do so in small, backward-compatible increments rather than blindly raising autonomy limits.

## Troubleshooting

- **`ModuleNotFoundError: stage10`:** run from `D:\LocalCodingAI` (not `backend`).
- **`healthcheck FAIL` with 404:** verify all Stage 1–9 routers are installed; start FastAPI on port 8000.
- **Missing Docker:** start Docker Desktop and verify the Linux engine.
- **Benchmark infrastructure error:** rebuild `localcodingai-python:stage7`; verify Ollama model with `ollama list`.
- **No Stage 9 history:** run at least one supervised Stage 9 task; `agent_audit` returns a clear error if the database does not exist.
- **Stage 9 plan fails:** review the existing Stage 9 output; the 3-file limit, file paths and repository context are still enforced.
- **Old training files:** run cleanup (preview first, then `--apply`). Customized files are left intact.
