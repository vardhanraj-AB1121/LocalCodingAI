"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import styles from "./RepairWorkspace.module.css";

type Source = { path: string; sha256: string };
type Check = { job_id?: string; status: string; exit_code: number | null; output: string };
type Edit = { path: string; diff: string; backup: string | null; time: string };
type Run = {
  id: string; project: string; instruction: string; status: string;
  fingerprint: string; files: Source[]; attempts: number;
  edits: Edit[]; checks: Check[]; events: { time: string; message: string }[];
  note: string;
};
type HistoryRow = { id: string; project: string; status: string; instruction: string };

async function api<T>(path: string, method: "GET" | "POST" = "GET", body?: unknown): Promise<T> {
  const res = await fetch(`/api/repair/${path}`, {
    method,
    headers: method === "POST" ? { "Content-Type": "application/json" } : undefined,
    body: method === "POST" ? JSON.stringify(body ?? {}) : undefined,
    cache: "no-store",
  });
  const text = await res.text();
  let data: unknown;
  try { data = JSON.parse(text); } catch { data = { detail: text }; }
  if (!res.ok) {
    const error = data as { detail?: unknown };
    throw new Error(typeof error.detail === "string" ? error.detail : `HTTP ${res.status}`);
  }
  return data as T;
}

export default function RepairWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [paths, setPaths] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [instruction, setInstruction] = useState("Fix the Python implementation so the existing pytest tests pass. Preserve public APIs and do not edit tests.");
  const [run, setRun] = useState<Run | null>(null);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const runId = run?.id;
  const runStatus = run?.status;

  const refreshProjects = useCallback(async () => {
    try {
      const result = await api<{ projects: string[] }>("projects");
      setProjects(result.projects);
      setProject(old => old && result.projects.includes(old) ? old : (result.projects[0] ?? ""));
    } catch (exc) { setError(String(exc)); }
  }, []);
  const refreshHistory = useCallback(async () => {
    try { setHistory((await api<{ runs: HistoryRow[] }>("runs")).runs); }
    catch { /* backend may be starting */ }
  }, []);

  useEffect(() => {
    let active = true;
    void api<{ projects: string[] }>("projects")
      .then(result => {
        if (!active) return;
        setProjects(result.projects);
        setProject(current => current && result.projects.includes(current)
          ? current : (result.projects[0] ?? ""));
      })
      .catch(exc => { if (active) setError(String(exc)); });
    void api<{ runs: HistoryRow[] }>("runs")
      .then(result => { if (active) setHistory(result.runs); })
      .catch(() => { /* backend may be starting */ });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!project) return;
    let cancelled = false;
    void api<{ files: string[] }>(`files/${encodeURIComponent(project)}`).then(data => {
      if (!cancelled) { setPaths(data.files); setSelected([]); }
    }).catch(exc => { if (!cancelled) setError(String(exc)); });
    return () => { cancelled = true; };
  }, [project]);

  useEffect(() => {
    if (!runId || !["running", "cancel_requested"].includes(runStatus ?? "")) return;
    let stopped = false;
    const update = async () => {
      try {
        const next = await api<Run>(`runs/${runId}`);
        if (!stopped) { setRun(next); if (next.status !== "running") void refreshHistory(); }
      } catch (exc) { if (!stopped) setError(String(exc)); }
    };
    const timer = setInterval(() => { void update(); }, 1200);
    return () => { stopped = true; clearInterval(timer); };
  }, [runId, runStatus, refreshHistory]);

  const act = async (operation: () => Promise<Run>) => {
    setBusy(true); setError("");
    try { setRun(await operation()); await refreshHistory(); }
    catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  };
  const create = () => act(() => api<Run>("runs", "POST", {
    project, instruction, allowed_paths: selected, test_preset: "pytest",
  }));
  const authorize = () => {
    if (!run) return;
    return act(() => api<Run>(`runs/${run.id}/authorize`, "POST", {
      fingerprint: run.fingerprint, scope_acknowledged: true,
    }));
  };
  const cancel = () => {
    if (!run) return;
    return act(() => api<Run>(`runs/${run.id}/cancel`, "POST", {}));
  };
  const toggle = (path: string, checked: boolean) => setSelected(old => {
    if (checked) return old.includes(path) || old.length >= 4 ? old : [...old, path];
    return old.filter(p => p !== path);
  });

  return <main className={styles.page}>
    <nav className={styles.nav}>
      <Link href="/">← Chat</Link><Link href="/builder">Stage 11 Builder</Link>
      <Link href="/sandbox">Docker Sandbox</Link><Link href="/files">File Workspace</Link>
    </nav>
    <header><h1>Stage 12 · Intelligent Self-Repair</h1>
      <p>One scoped approval. Docker pytest → identify failure → repair selected source → retest (up to 2 changes).</p>
    </header>
    {error && <div className={styles.error} role="alert">{error}</div>}
    <section className={styles.panel}>
      <h2>1. Choose a project and repair scope</h2>
      <div className={styles.inline}>
        <label className={styles.field}>Project
          <select value={project} onChange={e => { setProject(e.target.value); setPaths([]); setSelected([]); setRun(null); setAck(false); }}>
            <option value="" disabled>Select project</option>
            {projects.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => { void refreshProjects(); void refreshHistory(); }}>Refresh</button>
      </div>
      <p className={styles.hint}>Choose 1–4 existing implementation files. Test files cannot be changed automatically.</p>
      <div className={styles.fileList}>
        {paths.length === 0 ? <span>No editable Python files discovered.</span> : paths.map(path =>
          <label key={path} className={styles.fileChoice}>
            <input type="checkbox" checked={selected.includes(path)}
              onChange={e => toggle(path, e.target.checked)}
              disabled={!selected.includes(path) && selected.length >= 4}/>
            <code>{path}</code>
          </label>)}
      </div>
      <label className={styles.field}>Repair goal
        <textarea value={instruction} onChange={e => setInstruction(e.target.value)} rows={3}/>
      </label>
      <p className={styles.hint}>Verification preset: <strong>Python tests (pytest)</strong>. Syntax-only checks are deliberately not used as proof of functionality.</p>
      <button type="button" disabled={busy || !project || selected.length === 0 || instruction.trim().length < 8}
        onClick={() => { void create(); }}>Prepare repair scope (no execution)</button>
    </section>

    {run && <section className={styles.panel}>
      <div className={styles.inline}><h2>2. Review and authorize</h2><strong>{run.status}</strong></div>
      <p>{run.note}</p>
      <p>Project: <strong>{run.project}</strong> · Maximum edits: 2 · Current edits: {run.attempts}</p>
      <ul>{run.files.map(item => <li key={item.path}><code>{item.path}</code> · SHA256 {item.sha256.slice(0, 12)}…</li>)}</ul>
      {run.status === "awaiting_approval" && <>
        <label className={styles.ack}>
          <input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)}/>
          I authorize Docker pytest and up to 2 automatic replacements within these exact files. I understand previous edits are not automatically rolled back.
        </label>
        <button type="button" disabled={busy || !ack} onClick={() => { void authorize(); }}>Approve scope and start repair</button>
      </>}
      {["running", "cancel_requested"].includes(run.status) &&
        <button type="button" disabled={busy || run.status === "cancel_requested"}
          onClick={() => { void cancel(); }}>Stop repair run</button>}
      <button type="button" className={styles.secondary} onClick={() => { void act(() => api<Run>(`runs/${run.id}`)); }} disabled={busy}>Refresh status</button>
    </section>}

    {run && <section className={styles.panel}>
      <h2>3. Verification and repair history</h2>
      {run.checks.length === 0 && <p>No Docker test has finished.</p>}
      {run.checks.map((check, i) => <div className={styles.result} key={`${i}-${check.job_id ?? "none"}`}>
        <strong>Test {i + 1}: {check.status} (exit {check.exit_code ?? "?"})</strong>
        <pre>{check.output || "No captured output"}</pre>
      </div>)}
      {run.edits.map((edit, i) => <div className={styles.result} key={`${i}-${edit.path}`}>
        <h3>Repair {i + 1}: {edit.path}</h3>
        <p>Backup: <code>{edit.backup ?? "not available"}</code></p>
        <pre>{edit.diff}</pre>
      </div>)}
      <h3>Activity</h3>
      <ol>{run.events.map((event, i) => <li key={i}>{event.message}</li>)}</ol>
    </section>}

    <section className={styles.panel}><h2>Previous repair runs</h2>
      {history.length === 0 ? <p>No saved repair runs yet.</p> :
        history.map(item => <button type="button" key={item.id} className={styles.history}
          onClick={() => { setAck(false); void act(() => api<Run>(`runs/${item.id}`)); }}>
          <strong>{item.project}</strong> · {item.status}<span>{item.instruction.slice(0, 105)}</span>
        </button>)}
    </section>
    <p className={styles.hint}>Safety: localhost-only. Docker reduces execution risk but cannot guarantee total isolation. Stage 12 does not edit tests, delete files, install packages, or run unrestricted commands.</p>
  </main>;
}
