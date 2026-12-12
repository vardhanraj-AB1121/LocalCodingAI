"use client";
import Link from "next/link";


import { useEffect, useRef, useState } from "react";
import styles from "./BuilderWorkspace.module.css";

type FilePlan = {
  path: string; operation: "create" | "replace"; purpose: string;
  before_sha: string | null; content: string | null; diff: string | null;
};
type Verification = { id: string; status: string; exit_code?: number | null; output?: string };
type Run = {
  id: string; project: string; instruction: string; summary: string;
  status: string; note: string; files: FilePlan[]; folders: string[];
  drafted: number; fingerprint: string | null; test_preset: string; test_target: string;
  applied: { path: string; operation: string; backup: string | null }[];
  verification: Verification | null;
};
type RunSummary = Pick<Run, "id" | "project" | "instruction" | "status">;
const tests: [string, string][] = [
  ["python_syntax", "Python syntax check"], ["python_run", "Run Python file"],
  ["pytest", "Python tests"], ["node_check", "JavaScript syntax check"],
  ["node_run", "Run Node.js file"], ["npm_test", "npm test (offline)"],
  ["npm_build", "npm build (offline)"], ["java_compile", "Compile Java"],
  ["java_run", "Run Java source"],
];
const needsTarget = new Set(["python_syntax", "python_run", "node_check", "node_run", "java_compile", "java_run"]);

function errorMessage(err: unknown): string { return err instanceof Error ? err.message : String(err); }

async function api<T>(path: string, payload?: Record<string, unknown>): Promise<T> {
  const res = await fetch(`/api/builder/${path}`, {
    method: payload === undefined ? "GET" : "POST",
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const raw = await res.text();
  let data: Record<string, unknown> = {};
  try { data = JSON.parse(raw) as Record<string, unknown>; } catch { /* use status */ }
  if (!res.ok) throw new Error(String(data.detail ?? data.error ?? `HTTP ${res.status}`));
  return data as T;
}

export default function BuilderWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [instruction, setInstruction] = useState("");
  const [preset, setPreset] = useState("python_syntax");
  const [target, setTarget] = useState("app.py");
  const [run, setRun] = useState<Run | null>(null);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [ack, setAck] = useState(false);
  const [message, setMessage] = useState("");
  const stopDraftRef = useRef(false);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void Promise.all([api<{ projects: string[] }>("projects"), api<{ runs: RunSummary[] }>("runs")])
        .then(([p, r]) => {
          setProjects(p.projects); setProject(old => old || p.projects[0] || "");
          setHistory(r.runs);
        }).catch(err => setMessage(`Cannot load builder: ${errorMessage(err)}`));
    }, 0);
    return () => window.clearTimeout(handle);
  }, []);

  useEffect(() => {
    if (!run || run.status !== "verifying") return;
    const id = run.id;
    const interval = window.setInterval(() => {
      void api<Run>(`runs/${id}`).then(setRun).catch(err => setMessage(errorMessage(err)));
    }, 1800);
    return () => window.clearInterval(interval);
  }, [run]);

  async function refreshHistory() {
    const result = await api<{ runs: RunSummary[] }>("runs");
    setHistory(result.runs);
  }

  async function create() {
    if (busy || !project || instruction.trim().length < 8) return;
    setBusy(true); setRun(null); setAck(false);
    setMessage("Preparing a multi-file project plan. No files will be written.");
    try {
      const value = await api<Run>("runs", {
        project, instruction: instruction.trim(), test_preset: preset,
        test_target: needsTarget.has(preset) ? target.trim() : "",
      });
      setRun(value);
      await refreshHistory();
      setMessage("Review the planned files and their folders. Then generate drafts.");
    } catch (err) { setMessage(`Planning failed: ${errorMessage(err)}`); }
    finally { setBusy(false); }
  }

  async function draftAll() {
    if (!run || busy || run.status !== "drafting") return;
    setBusy(true); stopDraftRef.current = false;
    let current = run;
    try {
      while (current.status === "drafting" && !stopDraftRef.current) {
        setMessage(`Generating file ${current.drafted + 1}/${current.files.length}...`);
        current = await api<Run>(`runs/${current.id}/draft-next`, {});
        setRun(current);
      }
      setMessage(stopDraftRef.current ? "Paused after current file. Drafts are saved." : "All files drafted. Review every diff before authorizing.");
    } catch (err) { setMessage(`Generation stopped: ${errorMessage(err)}. Saved drafts can be resumed.`); }
    finally { setBusy(false); }
  }

  async function authorize() {
    if (!run || busy || run.status !== "awaiting_approval" || !ack || !run.fingerprint) return;
    if (!window.confirm(`Apply exactly ${run.files.length} reviewed files in ${run.project}, create required folders, and start the selected Docker check? Existing replacements are backed up. This may partially apply if a later file fails.`)) return;
    setBusy(true);
    setMessage("Applying reviewed changes through Stage 5. Do not close the server.");
    try {
      const result = await api<Run>(`runs/${run.id}/authorize`, { fingerprint: run.fingerprint, scope_acknowledged: true });
      setRun(result); setAck(false); setMessage(result.note);
      await refreshHistory();
    } catch (err) { setMessage(`Approval failed: ${errorMessage(err)}`); }
    finally { setBusy(false); }
  }

  async function openRun(id: string) {
    if (busy) return;
    setBusy(true); setAck(false); stopDraftRef.current = true;
    try { const result = await api<Run>(`runs/${id}`); setRun(result); setProject(result.project); setMessage(result.note); }
    catch (err) { setMessage(errorMessage(err)); }
    finally { setBusy(false); }
  }

  return <div className={styles.page}>
    <nav className={styles.nav}>
  <Link href="/">← Chat</Link>
  <Link href="/repository">Repository</Link>
  <Link href="/files">Files</Link>
  <Link href="/sandbox">Docker Sandbox</Link>
  <Link href="/autopilot">Stage 9</Link>
</nav>
    <header><h1>Multi-file Project Builder</h1><p>Stage 11 · Up to 12 files · Folder creation · Review-first execution</p></header>
    <section className={styles.panel}>
      <h2>1. Describe the application</h2>
      <div className={styles.controls}>
        <label>Project <select disabled={busy} value={project} onChange={e => setProject(e.target.value)}>
          {projects.length === 0 && <option value="">No workspaces found</option>}
          {projects.map(p => <option value={p} key={p}>{p}</option>)}
        </select></label>
        <button disabled={busy} onClick={() => void api<{ projects: string[] }>("projects").then(r => setProjects(r.projects)).catch(e => setMessage(errorMessage(e)))}>Refresh</button>
      </div>
      <label className={styles.stacked}>What should the agent build?
        <textarea disabled={busy} maxLength={2400} value={instruction} onChange={e => setInstruction(e.target.value)} placeholder="Create a small Python task manager with app.py, src/task_store.py, tests/test_tasks.py and a README. Include tests." />
      </label>
      <div className={styles.controls}>
        <label>Docker verification <select disabled={busy} value={preset} onChange={e => setPreset(e.target.value)}>{tests.map(([value, title]) => <option key={value} value={value}>{title}</option>)}</select></label>
        {needsTarget.has(preset) && <label>Target path <input disabled={busy} value={target} onChange={e => setTarget(e.target.value)} placeholder="app.py" /></label>}
      </div>
      <button className={styles.primary} disabled={busy || !project || instruction.trim().length < 8} onClick={() => void create()}>{busy ? "Working..." : "Plan project (no writes)"}</button>
    </section>
    {run && <>
      <section className={styles.panel}>
        <div className={styles.controls}><h2>2. Review plan</h2><span className={styles.statusTag}>{run.status.replaceAll("_", " ")}</span></div>
        <p>{run.summary}</p>
        <p className={styles.muted}>Project: {run.project} · Drafted: {run.drafted}/{run.files.length} · Test: {run.test_preset} {run.test_target}</p>
        {run.folders.length > 0 && <p className={styles.muted}>Folders: {run.folders.join(", ")}</p>}
        <ol>{run.files.map((f) => <li key={f.path}><strong>{f.operation}</strong> <code>{f.path}</code> — {f.purpose}
          {f.content !== null && <details><summary>Review generated code and diff</summary><h3>Diff</h3><pre>{f.diff || "No line-level diff available"}</pre><h3>Complete file</h3><pre>{f.content}</pre></details>}
          {f.content === null && <span className={styles.muted}> · not drafted</span>}
        </li>)}</ol>
        {run.status === "drafting" && <div className={styles.controls}>
          <button className={styles.primary} disabled={busy} onClick={() => void draftAll()}>{busy ? "Generating drafts..." : "Generate remaining file drafts"}</button>
          {busy && <button onClick={() => {stopDraftRef.current = true; setMessage("Stopping after the current file draft.");}}>Pause drafting</button>}
        </div>}
        {run.status === "awaiting_approval" && <div className={styles.approval}>
          <label className={styles.check}><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />
            I have reviewed the generated files and authorize these exact changes in <strong>{run.project}</strong> plus one restricted Docker check. No deletions or host commands. I understand partial changes may remain if a later step fails.</label>
          <button disabled={busy || !ack} className={styles.primary} onClick={() => void authorize()}>Approve and apply reviewed plan</button>
        </div>}
        <p className={styles.muted}>{run.note}</p>
      </section>
      {run.applied.length > 0 && <section className={styles.panel}>
        <h2>3. Applied changes</h2>
        <ul>{run.applied.map((f, i) => <li key={`${f.path}-${i}`}><code>{f.operation} {f.path}</code>{f.backup && " · backup saved"}</li>)}</ul>
      </section>}
      {run.verification && <section className={styles.panel}>
        <h2>4. Docker verification</h2><p>Status: <strong>{run.verification.status}</strong> · Exit code: {run.verification.exit_code ?? "pending"}</p>
        <pre>{run.verification.output || "Execution logs pending. Refresh to check status."}</pre>
        <button disabled={busy} onClick={() => void openRun(run.id)}>Refresh verification</button>
      </section>}
    </>}
    <section className={styles.panel}><h2>Previous builder runs</h2>
      <div className={styles.history}>{history.map(item => <button key={item.id} disabled={busy} onClick={() => void openRun(item.id)}>
        <strong>{item.instruction.slice(0, 110)}</strong><span>{item.project} · {item.status}</span>
      </button>)}</div>
      {history.length === 0 && <p className={styles.muted}>No saved builder runs yet.</p>}
    </section>
    <p className={styles.notice} role="status">{message}</p>
    <p className={styles.muted}>Runs are persistent, but applying edits is one-time. Stop and inspect partial changes before retrying after a crash. Stage 12 will add richer multi-file repair planning.</p>
  </div>;
}
