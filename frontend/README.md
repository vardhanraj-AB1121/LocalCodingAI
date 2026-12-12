# LocalCodingAI — Stage 2 (Next.js chat interface)

This frontend runs locally and forwards messages to the existing Stage 1 FastAPI service.

## Requirements

- Windows machine with Node.js 22 LTS (or a newer supported LTS)
- Existing Stage 1 backend on http://127.0.0.1:8000
- Ollama with qwen2.5-coder:3b on http://127.0.0.1:11434

## Installation

```powershell
cd D:\LocalCodingAI\frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000.

## Test and build

```powershell
npm run typecheck
npm run lint
npm run build
```

## Privacy and features

- No cloud AI inference, authentication, accounts, or third-party fonts
- Conversations persist only in this browser's localStorage until Stage 3 (SQLite)
- Browser history is capped to 25 conversations / 40 messages each
- Model context sent is capped to last 24 non-empty messages, and backend enforces 30 maximum
- The client cannot read/write project files or run terminal commands yet (Stages 5–7)
- Keep ports 3000 and 8000 bound to 127.0.0.1; this is not a secure LAN/public deployment

## Not included yet

Code-editing tools, persistent cross-browser conversations, repository indexing, safety sandbox, and autonomous actions are future stages.
