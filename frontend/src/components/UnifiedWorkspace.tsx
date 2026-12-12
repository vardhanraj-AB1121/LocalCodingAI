"use client";

import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { useEffect, useRef, useState } from "react";
import styles from "./UnifiedWorkspace.module.css";

type Conversation = { id: string; project: string; title: string; updated: string };
type Message = { id: string; role: "user" | "assistant"; text: string; run_id: string | null };
type Event = { at: string; stage: string; text: string };
type FileInfo = { path: string; bytes: number; operation: string; applied: boolean; backup?: string };
type Check = { preset: string; status: string; exit_code: number | null; output: string };
type Run = {
  id: string; conversation_id: string; project: string; instruction: string; stage: string; status: string;
  files: FileInfo[]; events: Event[]; checks: Check[]; repairs: { path: string; diff: string; backup?: string }[];
  artifact?: { filename: string; files: number; bytes: number; url: string } | null;
  verification?: string | null;
};
type ConversationDetail = Conversation & { messages: Message[]; runs: Run[] };
type Attachment = { name: string; content: string };

const TERMINAL = new Set(["completed", "verified", "needs_review", "unverified", "failed", "cancelled", "interrupted"]);

async function api<T>(path: string, payload?: unknown): Promise<T> {
  const response = await fetch(`/api/unified/${path}`, {
    method: payload === undefined ? "GET" : "POST",
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const raw = await response.text();
  let data: Record<string, unknown> = {};
  try { data = JSON.parse(raw) as Record<string, unknown>; } catch { /* report HTTP error */ }
  if (!response.ok) throw new Error(String(data.detail ?? `HTTP ${response.status}`));
  return data as T;
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function prettyTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
}

export default function UnifiedWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [newProject, setNewProject] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversation, setConversation] = useState<ConversationDetail | null>(null);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "build" | "ask">("auto");
  const [grantToken, setGrantToken] = useState("");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [selectedFile, setSelectedFile] = useState("");
  const [code, setCode] = useState("");
  const [view, setView] = useState<"activity" | "files" | "tests">("activity");
  const [showSidebar, setShowSidebar] = useState(true);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const activeProject = conversation?.project ?? project;
  const runId = run?.id;
  const runStatus = run?.status;
  const messageCount = conversation?.messages.length ?? 0;
  const eventCount = run?.events.length ?? 0;

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void Promise.all([api<{ projects: string[] }>("projects"), api<{ conversations: Conversation[] }>("conversations")])
        .then(([p, chats]) => {
          setProjects(p.projects);
          setConversations(chats.conversations);
          setProject(p.projects[0] ?? "");
          if (chats.conversations.length) {
            const newest = chats.conversations[0];
            void api<ConversationDetail>(`conversations/${newest.id}`)
              .then((data) => { setConversation(data); setProject(data.project); setRun(data.runs[0] ?? null); })
              .catch((error) => setNotice(messageOf(error)));
          }
        }).catch((error) => setNotice(`Cannot load the local app: ${messageOf(error)}`));
    }, 0);
    return () => window.clearTimeout(handle);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (activeProject) setGrantToken(window.sessionStorage.getItem(`localai-grant:${activeProject}`) ?? "");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [activeProject]);

  useEffect(() => {
    if (!runId || !runStatus || TERMINAL.has(runStatus)) return;
    const timer = window.setInterval(() => {
      void api<Run>(`runs/${runId}`).then((next) => {
        setRun(next);
        if (TERMINAL.has(next.status)) {
          void api<ConversationDetail>(`conversations/${next.conversation_id}`).then(setConversation).catch(() => {});
          void api<{ conversations: Conversation[] }>("conversations").then(v => setConversations(v.conversations)).catch(() => {});
        }
      }).catch((error) => setNotice(messageOf(error)));
    }, 1300);
    return () => window.clearInterval(timer);
  }, [runId, runStatus]);

  useEffect(() => {
    const timer = window.setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), 0);
    return () => window.clearTimeout(timer);
  }, [messageCount, eventCount]);

  async function openConversation(id: string) {
    if (busy) return;
    try {
      const data = await api<ConversationDetail>(`conversations/${id}`);
      setConversation(data); setRun(data.runs[0] ?? null); setProject(data.project);
      setSelectedFile(""); setCode(""); setNotice("");
    } catch (error) { setNotice(messageOf(error)); }
  }

  async function createConversation() {
    if (!project || busy) return;
    try {
      const result = await api<Conversation>("conversations", { project });
      await openConversation(result.id);
      const all = await api<{ conversations: Conversation[] }>("conversations");
      setConversations(all.conversations); setNotice(""); inputRef.current?.focus();
    } catch (error) { setNotice(messageOf(error)); }
  }

  async function createProject() {
    if (!newProject || busy) return;
    setBusy(true);
    try {
      const result = await api<{ project: string }>("projects", { name: newProject.trim() });
      const list = await api<{ projects: string[] }>("projects");
      setProjects(list.projects); setProject(result.project); setConversation(null); setRun(null);
      setNewProject(""); setNotice(`Workspace ${result.project} is ready. Authorize it once to enable automatic file changes.`);
    } catch (error) { setNotice(messageOf(error)); }
    finally { setBusy(false); }
  }

  async function authorize() {
    if (!activeProject) { setNotice("Select or create a project first."); return; }
    const approved = window.confirm(
      `Authorize Autonomous Mode for ${activeProject} in this session?\n\n` +
      "The assistant can create and replace source files, run fixed Docker checks, and attempt up to two repairs WITHOUT individual approval prompts. " +
      "No deletion, host shell commands, access outside this workspace, or secret files. Edited files are backed up. Continue?"
    );
    if (!approved) return;
    try {
      const result = await api<{ grant_token: string; project: string }>("grant", { project: activeProject, acknowledged: true });
      window.sessionStorage.setItem(`localai-grant:${result.project}`, result.grant_token);
      setGrantToken(result.grant_token);
      setNotice(`Autonomous Mode authorized for ${activeProject}. You can now request complete projects in this chat.`);
    } catch (error) { setNotice(messageOf(error)); }
  }

  async function addFiles(list: FileList | null) {
    if (!list) return;
    try {
      const candidates = Array.from(list).slice(0, 3 - attachments.length);
      const results: Attachment[] = [];
      for (const file of candidates) {
        if (file.size > 39000 || file.name.startsWith(".") || /[/\\]/.test(file.name))
          throw new Error("Only normal source/text files under 39 KB are supported.");
        const content = await file.text();
        if (content.includes("\u0000")) throw new Error("Binary attachments are not supported.");
        results.push({ name: file.name, content });
      }
      setAttachments(old => [...old, ...results].slice(0, 3));
    } catch (error) { setNotice(messageOf(error)); }
  }

  async function send() {
    if (busy || !input.trim()) return;
    setBusy(true); setNotice("");
    try {
      let current = conversation;
      if (!current) {
        if (!project) throw new Error("Select or create a workspace first.");
        const created = await api<Conversation>("conversations", { project });
        current = await api<ConversationDetail>(`conversations/${created.id}`);
        setConversation(current);
      }
      const started = await api<Run>("send", {
        conversation_id: current.id, text: input.trim(), mode, grant_token: grantToken, attachments,
      });
      setRun(started); setInput(""); setAttachments([]);
      const detail = await api<ConversationDetail>(`conversations/${current.id}`);
      setConversation(detail);
      setView("activity"); setSelectedFile(""); setCode("");
    } catch (error) { setNotice(`Could not start: ${messageOf(error)}`); }
    finally { setBusy(false); }
  }

  async function cancel() {
    if (!run || TERMINAL.has(run.status)) return;
    try { setRun(await api<Run>(`runs/${run.id}/cancel`, { grant_token: grantToken })); }
    catch (error) { setNotice(messageOf(error)); }
  }

  async function openFile(name: string) {
    if (!run) return;
    try {
      const result = await api<{ content: string }>(`runs/${run.id}/file?path=${encodeURIComponent(name)}`);
      setSelectedFile(name); setCode(result.content); setView("files");
    } catch (error) { setNotice(`Cannot read ${name}: ${messageOf(error)}`); }
  }

  const messages = conversation?.messages ?? [];
  const hasActiveRun = !!run && !TERMINAL.has(run.status);

  return <div className={styles.shell}>
    <aside className={`${styles.sidebar} ${!showSidebar ? styles.collapsed : ""}`}>
      <div className={styles.brand}><span className={styles.brandIcon}>⌘</span><strong>LocalCodingAI</strong><button title="Toggle sidebar" onClick={() => setShowSidebar(!showSidebar)}>☰</button></div>
      <button className={styles.newChat} onClick={() => void createConversation()} disabled={!project || busy}>＋ New chat</button>
      <div className={styles.sideLabel}>PROJECT</div>
      <select className={styles.select} value={project} onChange={e => { setProject(e.target.value); setConversation(null); setRun(null); }} disabled={hasActiveRun || busy}>
        <option value="">Select workspace</option>
        {projects.map(name => <option value={name} key={name}>{name}</option>)}
      </select>
      <div className={styles.createRow}><input aria-label="New workspace" value={newProject} onChange={e => setNewProject(e.target.value)} placeholder="New workspace name" maxLength={80}/><button title="Create workspace" onClick={() => void createProject()} disabled={!newProject.trim() || busy}>＋</button></div>
      <div className={styles.sideLabel}>CONVERSATIONS</div>
      <div className={styles.chatList}>{conversations.map(chat => <button key={chat.id} className={`${styles.chatLink} ${conversation?.id === chat.id ? styles.active : ""}`} onClick={() => void openConversation(chat.id)} disabled={busy} title={chat.title}>
        <span>{chat.title === "New conversation" ? `${chat.project} · New chat` : chat.title}</span><small>{chat.project}</small>
      </button>)}</div>
      <div className={styles.sideFooter}><span>● Local only · Ollama</span><Link href="/control">Control Center</Link><Link href="/legacy-chat">Previous chat</Link></div>
    </aside>

    <main className={styles.main}>
      <header className={styles.topbar}>
        <button className={styles.iconButton} onClick={() => setShowSidebar(!showSidebar)} aria-label="Toggle sidebar">☰</button>
        <strong>{activeProject || "Select a workspace"}</strong>
        <span className={styles.model}>qwen2.5-coder:3b · local</span>
        <button className={`${styles.grantButton} ${grantToken ? styles.granted : ""}`} onClick={() => void authorize()} title="Workspace-level autonomous authorization">
          {grantToken ? "✓ Autonomous authorized" : "Authorize Autonomous Mode"}
        </button>
      </header>
      <div className={styles.messages}>
        {messages.length === 0 && <div className={styles.welcome}>
          <div className={styles.welcomeIcon}>⌘</div>
          <h1>What should we build?</h1>
          <p>Describe your application once. I’ll generate the files, use Docker to test, attempt repairs, and package the project in this same window.</p>
          <div className={styles.suggestions}>
            {[
              "Create a Python task manager with pytest tests and a README.",
              "Build a responsive portfolio website with HTML, CSS and JavaScript.",
              "Explain the architecture of my selected project.",
            ].map(s => <button key={s} onClick={() => setInput(s)}>{s}</button>)}
          </div>
        </div>}
        {messages.map(msg => <div className={`${styles.message} ${msg.role === "user" ? styles.userMessage : styles.aiMessage}`} key={msg.id}>
          <div className={styles.avatar}>{msg.role === "user" ? "You" : "AI"}</div>
          <div className={styles.messageText}>{msg.role === "assistant" ?
            <div className={styles.markdown}><ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}
              components={{
                a: ({ children, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer">{children}</a>,
                img: ({ alt }) => <em>[Remote image omitted: {alt ?? "image"}]</em>,
              }}>{msg.text}</ReactMarkdown></div> : msg.text}</div>
        </div>)}
        {run && <div className={styles.runCard}>
          <div className={styles.runHead}><span className={TERMINAL.has(run.status) ? styles.dotDone : styles.dotRunning}/><strong>{TERMINAL.has(run.status) ? "Task finished" : "Agent working"}</strong><span>{run.stage.replaceAll("_", " ")} · {run.status}</span></div>
          <div className={styles.runSummary}>{run.events.at(-1)?.text ?? "Preparing..."}</div>
          <div className={styles.runNumbers}><span>{run.files.length} planned files</span><span>{run.repairs.length} repairs</span><span>{run.verification ?? "verification pending"}</span></div>
          {run.artifact && /^\/api\/unified\/artifacts\/[a-f0-9]{32}\?key=/.test(run.artifact.url) && <a className={styles.download} href={run.artifact.url} download={run.artifact.filename}>↓ Download {run.artifact.filename} ({run.artifact.files} files)</a>}
          {hasActiveRun && <button className={styles.stop} onClick={() => void cancel()}>Stop run</button>}
          <button className={styles.showDetails} onClick={() => setView("activity")}>View steps and logs →</button>
        </div>}
        <div ref={bottomRef}/>
      </div>
      <div className={styles.composerWrap}>
        {!!notice && <div role="status" className={styles.notice}>{notice} <button onClick={() => setNotice("")}>×</button></div>}
        {attachments.length > 0 && <div className={styles.attachments}>{attachments.map((item,i) => <span key={`${item.name}-${i}`}>▤ {item.name}<button aria-label={`Remove ${item.name}`} onClick={() => setAttachments(a => a.filter((_,j) => i!==j))}>×</button></span>)}</div>}
        <div className={styles.composer}>
          <textarea ref={inputRef} rows={2} maxLength={6000} value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); }
          }} placeholder="Message LocalCodingAI… describe the full project or ask a question" disabled={busy || hasActiveRun}/>
          <div className={styles.composerBottom}>
            <label className={styles.attachButton}>＋ Attach text files<input type="file" multiple accept=".py,.pyi,.js,.ts,.tsx,.jsx,.java,.go,.rs,.md,.txt,.json,.yaml,.yml,.toml,.html,.css,.xml,.sql" onChange={e => { void addFiles(e.target.files); e.target.value = ""; }} disabled={busy || hasActiveRun}/></label>
            <select aria-label="Assistant mode" value={mode} onChange={e=>setMode(e.target.value as "auto" | "build" | "ask")} disabled={busy || hasActiveRun}>
              <option value="auto">Autonomous · auto-detect</option><option value="build">Build / edit files</option><option value="ask">Ask only · no writes</option>
            </select>
            <button className={styles.sendButton} onClick={() => void send()} disabled={!input.trim() || busy || hasActiveRun}>↑</button>
          </div>
        </div>
        <div className={styles.disclaimer}>Autonomous writes require a workspace grant. Tests run in restricted Docker; failures may need review. No cloud API.</div>
      </div>
    </main>

    <aside className={styles.activity}>
      <div className={styles.activityTitle}><strong>Workspace activity</strong><span>{run?.status ?? "idle"}</span></div>
      <div className={styles.tabs}>
        {(["activity","files","tests"] as const).map(tab => <button key={tab} className={view===tab?styles.currentTab:""} onClick={()=>setView(tab)}>{tab === "activity" ? "Steps" : tab === "files" ? "Files" : "Tests"}</button>)}
      </div>
      <div className={styles.panelContent}>
        {!run && <p className={styles.emptyPanel}>Start a chat request to see generated source files, execution logs, and downloadable artifacts here.</p>}
        {run && view === "activity" && <div className={styles.events}>
          {run.events.map((event,i) => <div key={`${event.at}-${i}`} className={styles.event}><div><b>{event.stage}</b><time>{prettyTime(event.at)}</time></div><pre>{event.text}</pre></div>)}
        </div>}
        {run && view === "files" && <div className={styles.filePanel}>
          {run.files.map(item => <button className={`${styles.fileItem} ${selectedFile === item.path ? styles.currentFile : ""}`} onClick={() => void openFile(item.path)} key={item.path} disabled={!item.applied}>▤ {item.path} <small>{item.applied ? "view" : "drafting"}</small></button>)}
          {selectedFile && <><div className={styles.codeName}>{selectedFile}<button onClick={()=>navigator.clipboard.writeText(code)}>Copy</button></div><pre className={styles.sourceCode}>{code}</pre></>}
          {run.artifact && <a className={styles.download} href={run.artifact.url}>↓ Download ZIP</a>}
        </div>}
        {run && view === "tests" && <div className={styles.events}>
          {run.checks.map((test,i) => <details key={i} open={i === run.checks.length-1} className={styles.test}><summary>{test.preset}: {test.status} (exit {test.exit_code ?? "?"})</summary><pre>{test.output}</pre></details>)}
          {run.repairs.map((repair,i) => <details className={styles.test} key={`${repair.path}-${i}`}><summary>Repair {i+1}: {repair.path}</summary><pre>{repair.diff}</pre></details>)}
          {run.checks.length===0 && <p className={styles.emptyPanel}>Docker output appears here after generation and application.</p>}
        </div>}
      </div>
    </aside>
  </div>;
}
