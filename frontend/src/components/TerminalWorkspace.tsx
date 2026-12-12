"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleStop, Code2, Play, RefreshCw, TerminalSquare, WandSparkles } from "lucide-react";
import styles from "./TerminalWorkspace.module.css";

type Preset = { id: string; label: string; description: string };
type Preview = { token: string; project: string; preset: string; target: string; command: string; cwd: string; warning: string; expires_in_seconds: number };
type Job = {
  id: string; project: string; command: string; preset: string; target: string;
  status: string; output?: string; summary: string; exit_code: number | null;
  created_at: string; started_at: string | null; finished_at: string | null;
  truncated: boolean;
};
type Diagnose = { analysis: string; model: string };

type ApiError = { detail?: string; error?: string };
async function api<T>(path: string, payload?: object): Promise<T> {
  const response = await fetch(`/api/terminal/${path}`, {
    method: payload === undefined ? "GET" : "POST",
    body: payload === undefined ? undefined : JSON.stringify(payload),
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    cache: "no-store",
  });
  let result: ApiError;
  try { result = await response.json() as ApiError; }
  catch { throw new Error(`Invalid server response (HTTP ${response.status})`); }
  if (!response.ok) throw new Error(result.detail ?? result.error ?? `HTTP ${response.status}`);
  return result as T;
}
function message(e: unknown) { return e instanceof Error ? e.message : String(e); }

export default function TerminalWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [presets, setPresets] = useState<Preset[]>([]);
  const [preset, setPreset] = useState("python_syntax");
  const [target, setTarget] = useState("hello.py");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<Job[]>([]);
  const [diagnosis, setDiagnosis] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("Choose a project and review a command before running it.");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void api<{ projects: string[] }>("projects")
        .then(data => { setProjects(data.projects); setProject(data.projects[0] ?? ""); })
        .catch(error => setStatus(`Connection error: ${message(error)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!project) return;
    const timer = window.setTimeout(() => {
      void Promise.all([
        api<{ presets: Preset[] }>(`presets/${encodeURIComponent(project)}`),
        api<{ jobs: Job[] }>(`jobs?project=${encodeURIComponent(project)}`),
      ]).then(([available, earlier]) => {
        setPresets(available.presets);
        setHistory(earlier.jobs);
      }).catch(error => setStatus(`Could not load project: ${message(error)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [project]);

  useEffect(() => {
    if (!job?.id || !["running", "queued"].includes(job.status)) return;
    const timer = window.setInterval(() => {
      void api<Job>(`jobs/${job.id}`).then(data => {
        setJob(data);
      }).catch(error => setStatus(`Could not update execution: ${message(error)}`));
    }, 650);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);

  const needsTarget = ["python_syntax", "python_run", "java_compile"].includes(preset);
  const active = job !== null && ["running", "queued"].includes(job.status);

  async function refresh() {
    setBusy(true);
    try {
      const [list, records] = await Promise.all([
        api<{ projects: string[] }>("projects"),
        api<{ jobs: Job[] }>(`jobs${project ? `?project=${encodeURIComponent(project)}` : ""}`),
      ]);
      setProjects(list.projects);
      setProject(current => list.projects.includes(current) ? current : (list.projects[0] ?? ""));
      setHistory(records.jobs);
      setStatus("Project and execution history refreshed.");
    } catch (error) { setStatus(`Refresh failed: ${message(error)}`); }
    finally { setBusy(false); }
  }

  async function prepare() {
    if (!project || busy || active) return;
    setBusy(true); setPreview(null); setDiagnosis("");
    try {
      const data = await api<Preview>("preview", { project, preset, target: needsTarget ? target.trim() : "" });
      setPreview(data);
      setStatus("Command preview ready. The command has NOT run yet.");
    } catch (error) { setStatus(`Preview rejected: ${message(error)}`); }
    finally { setBusy(false); }
  }

  async function execute() {
    if (!preview || busy || active) return;
    if (!window.confirm(`Run on your Windows laptop WITHOUT Docker isolation?\n\nProject: ${preview.project}\nCommand: ${preview.command}\n\nApprove execution only if you trust this project's code.`)) return;
    setBusy(true);
    const token = preview.token;
    setPreview(null);
    try {
      const data = await api<Job>("apply", { token });
      setJob(data);
      setStatus("Execution started. Output updates automatically.");
    } catch (error) { setStatus(`Could not start: ${message(error)}. Create a fresh preview.`); }
    finally { setBusy(false); }
  }

  async function stop() {
    if (!job || busy) return;
    setBusy(true);
    try {
      await api(`jobs/${job.id}/cancel`, {});
      setStatus("Cancellation requested. Waiting for process termination.");
    } catch (error) { setStatus(`Stop failed: ${message(error)}`); }
    finally { setBusy(false); }
  }

  async function explain() {
    if (!job || busy || active) return;
    setBusy(true);
    setDiagnosis("");
    try {
      const data = await api<Diagnose>(`jobs/${job.id}/diagnose`, {});
      setDiagnosis(data.analysis);
      setStatus(`Analysis generated locally with ${data.model}. No files modified.`);
    } catch (error) { setStatus(`Diagnosis unavailable: ${message(error)}`); }
    finally { setBusy(false); }
  }

  async function loadPrevious(id: string) {
    setDiagnosis("");
    try {
      const data = await api<Job>(`jobs/${id}`);
      setJob(data);
      setStatus(`Opened saved execution ${id.slice(0, 8)}.`);
    } catch (error) { setStatus(`Cannot open log: ${message(error)}`); }
  }

  return (
    <div className={styles.root}>
      <div className={styles.header}>
        <TerminalSquare size={32} aria-hidden />
        <div><h1>Terminal & Debugging</h1><p>Stage 6 · Local Windows · Approved commands only</p></div>
      </div>
      <div className={styles.warning}><AlertTriangle size={18} />
        <span><strong>Not sandboxed:</strong> Python programs, tests, and npm scripts may access or modify files outside your project. Execute only trusted projects. Stage 7 adds Docker isolation.</span>
      </div>
      <section className={styles.panel}>
        <h2>1. Choose what to run</h2>
        <div className={styles.row}>
          <label htmlFor="terminal-project">Project</label>
          <select id="terminal-project" value={project} disabled={busy || active} onChange={event => {
            setProject(event.target.value); setPreview(null); setJob(null); setDiagnosis(""); setHistory([]);
          }}>
            {projects.length === 0 && <option value="">No projects found</option>}
            {projects.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
          <button onClick={() => void refresh()} disabled={busy}><RefreshCw size={15}/> Refresh</button>
        </div>
        <div className={styles.row}>
          <label htmlFor="terminal-preset">Command</label>
          <select id="terminal-preset" value={preset} disabled={busy || active} onChange={event => { setPreset(event.target.value); setPreview(null); }}>
            {presets.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </div>
        <p className={styles.hint}>{presets.find(item => item.id === preset)?.description ?? "Choose an approved command preset."}</p>
        {needsTarget && <>
          <label htmlFor="terminal-target">Project-relative file path</label>
          <input id="terminal-target" type="text" placeholder="hello.py or src/main.py" value={target}
            disabled={busy || active} onChange={event => {setTarget(event.target.value); setPreview(null);}} />
        </>}
        <div className={styles.row}>
          <button className={styles.primary} disabled={busy || !project || active} onClick={() => void prepare()}><Code2 size={16}/> Preview command</button>
        </div>
        {preview && <div className={styles.review}>
          <strong>2. Review before running</strong>
          <p>Project: <code>{preview.project}</code></p>
          <p>Working directory: <code>{preview.cwd}</code></p>
          <p>Exact command: <code>{preview.command}</code></p>
          <p className={styles.hint}>Approval expires in {preview.expires_in_seconds} seconds.</p>
          <button className={styles.primary} disabled={busy || active} onClick={() => void execute()}><Play size={16}/> Approve and execute</button>
        </div>}
      </section>
      <section className={styles.panel}>
        <div className={styles.row}><h2>3. Execution output</h2>
          {job && <span className={styles.pill}>{job.status}{job.exit_code !== null ? ` · exit ${job.exit_code}` : ""}</span>}
        </div>
        {job ? <>
          <p className={styles.hint}><code>{job.command}</code> · {job.project}</p>
          <pre className={styles.output}>{job.output || (active ? "Running..." : "(No output)")}{job.truncated ? "\n[Output truncated at 96,000 characters]" : ""}</pre>
          <div className={styles.status}>{job.summary}</div>
          <div className={styles.row}>
            {active && <button disabled={busy} onClick={() => void stop()}><CircleStop size={16}/> Stop execution</button>}
            {!active && <button disabled={busy} onClick={() => void explain()}><WandSparkles size={16}/> Explain result with local AI</button>}
            {!active && job.status === "completed" && <span className={styles.success}><CheckCircle2 size={16}/> Finished successfully</span>}
          </div>
          {diagnosis && <div className={styles.diagnosis}><strong>Local AI diagnosis</strong><pre>{diagnosis}</pre></div>}
        </> : <p className={styles.hint}>No execution selected yet. Preview and approve a command to begin.</p>}
      </section>
      <section className={styles.panel}>
        <h2>Previous execution logs</h2>
        {history.length === 0 ? <p className={styles.hint}>No saved execution logs for this project yet.</p> :
          <ul className={styles.history}>{history.slice(0, 20).map(item =>
            <li key={item.id}>
              <button onClick={() => void loadPrevious(item.id)}>
                <span><strong>{item.command}</strong> · {item.status}</span>
                <small>{item.created_at.replace("T", " ").slice(0, 19)} UTC</small>
              </button>
            </li>)}</ul>}
      </section>
      <div role="status" aria-live="polite" className={styles.status}>{status}</div>
    </div>
  );
}
