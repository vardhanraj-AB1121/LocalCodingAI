<div align="center">

# 🤖 LocalCodingAI

### Your private, autonomous AI software engineer — running locally on your own laptop.

**Describe a project. Let the assistant plan, write, test, repair, and package it — all from one chat window.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-TypeScript-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-Local_LLM-303030?style=for-the-badge)
![Docker](https://img.shields.io/badge/Docker-Sandbox-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Windows](https://img.shields.io/badge/Platform-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white)

**Local-first** · **No hosted inference API required** · **Workspace-scoped autonomy** · **Single-window workflow**

</div>

---

## 📖 Overview

**LocalCodingAI** is a personal, local-first coding assistant that combines a ChatGPT-style interface with a controlled autonomous development workflow. It uses **Next.js** for the chat experience, **FastAPI** for the coding services, **Ollama** for local inference, **SQLite** for persistent context, and a **Docker sandbox** for supported code execution and tests.

In **Autonomous Mode**, you authorize a workspace, describe what you want to build, and the assistant attempts to create or update the project, run checks, repair failures within set limits, and provide a downloadable **ZIP** — without requiring you to switch between separate tools for every step.

It is intended for **personal, local use**, not as a public SaaS or a VS Code extension. Generated code should still be reviewed, especially before using it for important workloads.

## ✨ Features

| Capability | What it does |
|---|---|
| 💬 **Unified AI chat** | One interface for conversations, workspace selection, progress, logs, code previews, and downloads. |
| 🤖 **Autonomous coding** | Coordinates planning, file generation, edits, Docker verification, and bounded repair from a single request. |
| 🏗️ **Multi-file project builder** | Creates source files, nested directories, tests, configuration, and documentation; the unified workflow supports up to 16 files per run. |
| 📝 **Existing-project edits** | Reads authorized project files and attempts changes, refactors, and feature additions. |
| 🧪 **Docker verification** | Runs supported tests and execution presets in an isolated Linux-container environment. |
| 🔧 **Automatic self-repair** | Uses error output to attempt up to two bounded source-code fixes and rerun tests. |
| 🧠 **Project intelligence** | Indexes repository structure and records project decisions, notes, and change history. |
| 💾 **Persistent conversations** | Stores local chat and project context in SQLite databases. |
| 📦 **ZIP export** | Packages eligible project files and makes them available to download from the chat. |
| 📊 **GPU monitoring** | Benchmarks Ollama profiles and reports local GPU/model performance. |
| 🛡️ **Safety controls** | Requires a workspace grant for autonomous writes; blocks unsafe paths and excludes secret or runtime files from exports. |
| 🚀 **One-click launcher** | Starts the local backend and frontend on Windows and opens the assistant in a browser. |

---

## 🏗️ System Architecture

> **Architecture diagram:**

![LocalCodingAI system architecture](docs/architecture.png)

**High-level flow:**

```mermaid
flowchart LR
    U[User] --> UI[Next.js Unified Chat]
    UI <--> API[FastAPI Backend]
    API <--> LLM[Ollama: qwen2.5-coder:3b]
    API <--> MEM[(SQLite Memory and Context)]
    API --> AG[Autonomous Controller]
    AG --> PLAN[Plan and Generate]
    PLAN --> FILES[Authorized Project Workspace]
    FILES --> TEST[Docker Tests]
    TEST -->|Failed, within limits| REPAIR[Source Repair]
    REPAIR --> TEST
    TEST -->|Verified or reported| ZIP[ZIP and File Previews]
    ZIP --> UI
```

The controller reuses dedicated repository, file-editing, sandbox, builder, memory, and repair services. The dashboard also provides standalone diagnostics for local services and model performance.

---

## 🧰 Technology Stack

| Layer | Technology |
|---|---|
| Interface | Next.js, React, TypeScript, CSS Modules |
| Backend / API | Python, FastAPI, Pydantic, Uvicorn |
| Local model runtime | Ollama |
| Default coding model | `qwen2.5-coder:3b` |
| Agent workflows | Python autonomous controller; LangGraph-based engineering workflow |
| Project context and history | SQLite, repository indexing and source inspection |
| Code execution | Docker Desktop, Linux containers, pytest |
| Performance profiling | Ollama metrics, NVIDIA GPU tools when available |
| Target development environment | Windows 10/11; WSL 2 for Docker Linux containers |

> The model is downloaded separately through Ollama. Model weights and local user data are **not** part of this Git repository.

## 🔄 How Autonomous Mode Works

```text
Your prompt
   ↓
Understand request + load project context
   ↓
Plan files and changes
   ↓
Generate and write files in an authorized workspace
   ↓
Run supported tests in Docker
   ↓
Analyze failures → repair → retest (bounded attempts)
   ↓
Show status, generated files, logs, and downloadable ZIP
```

**Autonomous Mode** performs eligible operations without per-file clicks *after you explicitly grant access to a selected workspace*. **Review Mode** and individual service pages remain available when you want tighter control. Dangerous operations and unauthorized paths are blocked; a failed or interrupted run can require manual review, and applied changes are not necessarily rolled back automatically.

---

## 📁 Repository Structure

```text
LocalCodingAI/
├── backend/
│   ├── app/                  # FastAPI and coding services
│   │   ├── unified/          # Single-window autonomous workflow
│   │   ├── builder/          # Multi-file project generation
│   │   ├── selfrepair/       # Bounded repair and retesting
│   │   ├── projectcontext/   # Persistent repository context
│   │   ├── modelperformance/ # Ollama benchmarking
│   │   └── release/          # Local system checks
│   └── tests/                # Backend and safety tests
├── frontend/
│   └── src/                  # Next.js chat, components, API routes
├── docker/                   # Sandbox resources
├── docs/                     # Guides and architecture image
│   └── architecture.png
├── scripts/                  # Setup, verification and launcher tools
├── stage10/                  # Local evaluation and benchmark utilities
├── stage14/
│   └── modelfiles/           # Ollama fast/balanced profiles
├── Launch_LocalCodingAI.cmd # Windows one-click launcher
├── .gitignore
└── README.md
```

**Not included in Git:** `data/`, `workspaces/`, `docker-data/`, `models/`, `ollama/`, virtual environments, `node_modules/`, caches, secrets, and downloaded model weights. These are created or installed locally as needed.

---

## ⚙️ Prerequisites

- **Windows 10/11** with PowerShell.
- **Python 3.12** (the project's tested development environment).
- **Node.js and npm** compatible with the installed Next.js version.
- **Ollama** with the `qwen2.5-coder:3b` model.
- **Docker Desktop** using **Linux containers**, with WSL 2 / virtualization enabled for sandbox verification.
- **NVIDIA GPU optional**; a 4 GB RTX 3050 was used during local development. CPU inference is possible but slower.

All inference runs locally through Ollama; downloading dependencies and model files during initial setup still requires an internet connection.

## 🚀 Getting Started (Windows)

### 1. Clone the repository

```powershell
git clone https://github.com/vardhanrajt6-pixel/LocalCodingAI.git
cd LocalCodingAI
```

Replace `YOUR_USERNAME` with your GitHub username and use your actual repository name.

### 2. Install the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
```

> If your checked-in backend uses a different dependency manifest, install from that manifest instead. Do not commit the `.venv` directory.

### 3. Install the frontend

```powershell
cd frontend
npm ci
cd ..
```

### 4. Install and prepare Ollama

Install [Ollama](https://ollama.com/download) and download the coding model:

```powershell
ollama pull qwen2.5-coder:3b
ollama list
```

Ensure Ollama is serving locally on `127.0.0.1:11434`. If Docker verification is needed, start Docker Desktop in Linux-container mode.

### 5. Launch LocalCodingAI

Double-click **`Launch_LocalCodingAI.cmd`** in the repository root. It starts the backend/frontend using local configuration and opens the chat.

Alternatively, use two PowerShell terminals:

**Backend**

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Frontend**

```powershell
cd frontend
npm run dev -- --hostname 127.0.0.1
```

| Service | Local address |
|---|---|
| Unified chat | http://127.0.0.1:3000/ |
| FastAPI documentation | http://127.0.0.1:8000/docs |
| Ollama API | http://127.0.0.1:11434/ |
| Health / diagnostics | http://127.0.0.1:3000/control |

---

## 💬 Example Requests

**Create a project**

> Create a Python task manager with add, list, update, and delete features, pytest tests, a README, and a downloadable ZIP. Test it in Docker and repair errors automatically.

**Extend a project**

> Add task priorities and due dates to this project. Update the tests, rerun them, and give me the updated ZIP.

**Investigate an issue**

> Read this project's source, find why its tests fail, explain the issue, and fix it within the authorized workspace.

**Package existing files**

> Download a ZIP of this project.

**First use:** select or create a project in the left sidebar, authorize Autonomous Mode for that workspace, and send your request. You can inspect progress, files, logs, and downloads in the same window.

---

## 🧪 Verification

Run the backend and frontend checks before relying on an updated checkout:

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# Frontend (in another terminal, from repository root)
cd frontend
npm run typecheck
npm run lint
npm run build
```

For an end-to-end check, use a **new demo workspace** and confirm: project generation → Docker test → optional repair → ZIP download. Backend unit tests and successful syntax checks do **not** guarantee every AI-generated application is functionally correct.

## 🔐 Privacy & Security

- **Local inference:** the configured coding model runs via Ollama on your machine; no hosted model API is required.
- **Explicit workspace grant:** Autonomous Mode needs authorization for a selected workspace before it writes files.
- **Restricted execution:** supported code tests run inside Docker rather than unrestricted host shell execution.
- **Path and export safeguards:** unsafe paths and secret/runtime files are excluded or blocked by the relevant services.
- **Local persistence:** SQLite chat history, project data, backups, and downloaded model weights should remain outside Git.
- **Loopback services:** run the application on `127.0.0.1`, not publicly accessible interfaces. This project is **not** a hardened, authenticated public service.

**Before publishing:** inspect `git status`, check for secrets in tracked files and Git history, and ensure `.gitignore` excludes `.env*`, personal workspaces, databases, model weights, backups, and build outputs. Docker isolation and permission checks reduce risk but do not make generated code risk-free.

## ⚠️ Known Limitations

- Coding quality depends on the local model; `qwen2.5-coder:3b` can produce incomplete or inconsistent projects.
- Generation, testing, and repair are **bounded**, not unlimited or guaranteed to succeed.
- The unified workflow currently has a per-run file-count limit and text-oriented attachment support.
- Some verification presets are language-specific; not every project has a supported automatic test path.
- Failed or interrupted work can leave approved partial changes for review; rollback is not always automatic.
- The current setup targets **Windows local development**, not public deployment or SaaS hosting.

## 🗺️ Potential Improvements

- [ ] Improve model compatibility and recovery on larger codebases.
- [ ] Add resumable, checkpointed autonomous tasks with explicit rollback support.
- [ ] Extend sandbox verification to more languages and frameworks.
- [ ] Add richer artifact previews, file diffs, and project export formats.
- [ ] Improve clean-install portability across different Windows machines.

## 🤝 Contributing

Suggestions and improvements are welcome. If contributing, keep the local-only design and security constraints in mind; include tests for changes to file access, agent execution, and sandbox behavior.

## 📄 License

No license is declared in this README. If you want to allow others to use or redistribute the code, add an appropriate `LICENSE` file and update this section. Publishing code on GitHub does not automatically grant an open-source license.

---

<div align="center">

**LocalCodingAI — From a single prompt to a tested, downloadable project, on your own machine.**

*Built for local, personal software development.*

</div>
