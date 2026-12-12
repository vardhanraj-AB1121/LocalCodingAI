"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleStop, Code2, Play, RefreshCw, ShieldCheck, WandSparkles } from "lucide-react";
import styles from "./SandboxWorkspace.module.css";

type Preset = { id: string; label: string; description: string };
type Preview = {
  token: string; project: string; preset: string; target: string;
  image: string; command: string; source_files: number; source_bytes: number;
  expires_in_seconds: number; warning: string;
};
type Job = {
  id: string; project: string; command: string; preset: string; target: string;
  image: string; status: string; output: string; summary: string;
  exit_code: number | null; truncated: boolean;
  created_at: string; started_at: string | null; finished_at: string | null;
};
type ApiError = { detail?: string; error?: string };
function describe(error: unknown): string { return error instanceof Error ? error.message : String(error); }

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(`/api/sandbox/${path}`, {
    method: body === undefined ? "GET" : "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    cache: "no-store",
  });
  let value: ApiError;
  try { value = await response.json() as ApiError; }
  catch { throw new Error(`Invalid server response (HTTP ${response.status})`); }
  if (!response.ok) throw new Error(value.detail ?? value.error ?? `HTTP ${response.status}`);
  return value as T;
}

export default function SandboxWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [presets, setPresets] = useState<Preset[]>([]);
  const [preset, setPreset] = useState("python_syntax");
  const [target, setTarget] = useState("hello.py");
  const [health, setHealth] = useState<{ docker_ready: boolean; mode: string; reason?: string } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<Job[]>([]);
  const [diagnosis, setDiagnosis] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("Choose a project and a Docker command. All commands require your approval.");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void Promise.all([
        request<{ projects: string[] }>("projects"),
        request<{ docker_ready: boolean; mode: string; reason?: string }>("health"),
      ]).then(([data, info]) => {
        setProjects(data.projects); setProject(data.projects[0] ?? ""); setHealth(info);
      }).catch(error => setStatus(`Backend error: ${describe(error)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!project) return;
    const timer = window.setTimeout(() => {
      void Promise.all([
        request<{ presets: Preset[] }>(`presets/${encodeURIComponent(project)}`),
        request<{ jobs: Job[] }>(`jobs?project=${encodeURIComponent(project)}`),
      ]).then(([available, previous]) => {
        setPresets(available.presets); setHistory(previous.jobs);
      }).catch(error => setStatus(`Could not load project: ${describe(error)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [project]);

  useEffect(() => {
    if (!job?.id || !["running", "queued"].includes(job.status)) return;
    const timer = window.setInterval(() => {
      void request<Job>(`jobs/${job.id}`).then(setJob)
        .catch(error => setStatus(`Cannot update job: ${describe(error)}`));
    }, 600);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);

  const needsTarget = ["python_syntax", "python_run", "node_check", "node_run", "java_compile", "java_run"].includes(preset);
  const active = job !== null && ["queued", "running"].includes(job.status);

  async function refresh() {
    setBusy(true);
    try {
      const [data, info] = await Promise.all([
        request<{ projects: string[] }>("projects"),
        request<{ docker_ready: boolean; mode: string; reason?: string }>("health"),
      ]);
      setProjects(data.projects); setHealth(info);
      setProject(current => data.projects.includes(current) ? current : data.projects[0] ?? "");
      setStatus("Refreshed projects and Docker status.");
    } catch (error) { setStatus(`Refresh failed: ${describe(error)}`); }
    finally { setBusy(false); }
  }
  async function prepare() {
    if (!project || busy || active) return;
    setBusy(true); setPreview(null); setDiagnosis("");
    try {
      const result = await request<Preview>("preview", { project, preset, target: needsTarget ? target.trim() : "" });
      setPreview(result);
      setStatus("Preview created. No code has run yet.");
    } catch (error) { setStatus(`Preview rejected: ${describe(error)}`); }
    finally { setBusy(false); }
  }
  async function execute() {
    if (!preview || busy || active) return;
    if (!window.confirm(`Run this command in a restricted Docker container?\n\nProject: ${preview.project}\nImage: ${preview.image}\nCommand: ${preview.command}\n\nOnly copied source files will be mounted read-only. No network access.`)) return;
    setBusy(true); const token = preview.token; setPreview(null);
    try {
      const result = await request<Job>("apply", { token });
      setJob(result); setStatus("Container launched. Output will update automatically.");
    } catch (error) { setStatus(`Could not start Docker: ${describe(error)}. Preview again.`); }
    finally { setBusy(false); }
  }
  async function cancel() {
    if (!job || busy) return;
    setBusy(true);
    try {
      await request(`jobs/${job.id}/cancel`, {});
      setStatus("Container cancellation requested.");
    } catch (error) { setStatus(`Stop failed: ${describe(error)}`); }
    finally { setBusy(false); }
  }
  async function explain() {
    if (!job || busy || active) return;
    setBusy(true); setDiagnosis("");
    try {
      const result = await request<{ analysis: string; model: string }>(`jobs/${job.id}/diagnose`, {});
      setDiagnosis(result.analysis); setStatus(`Analyzed using ${result.model}. No source files changed.`);
    } catch (error) { setStatus(`Diagnosis failed: ${describe(error)}`); }
    finally { setBusy(false); }
  }
  async function loadLog(id: string) {
    try { setJob(await request<Job>(`jobs/${id}`)); setDiagnosis(""); }
    catch (error) { setStatus(`Cannot open log: ${describe(error)}`); }
  }

  return <div className={styles.root}>
    <div className={styles.header}>
      <ShieldCheck size={32} aria-hidden />
      <div><h1>Docker Sandbox</h1><p>Stage 7 · Restricted, approval-based, CPU-only execution</p></div>
    </div>
    <div className={styles.warning}><AlertTriangle size={18}/>
      <span>Containers provide stronger isolation than Stage 6 host execution, but not a perfect security boundary. Avoid executing truly malicious programs. Stage 6 remains a separate, less-safe interface.</span>
    </div>
    <div className={health?.docker_ready ? styles.ready : styles.notready}>
      {health?.docker_ready
        ? "Docker Desktop is connected in Linux container mode."
        : `Docker not ready: ${health?.reason || "Cannot reach the health endpoint. Check FastAPI and refresh."}`}

    </div>
    <section className={styles.panel}>
      <h2>1. Select project and command</h2>
      <div className={styles.row}>
        <label htmlFor="sandbox-project">Project</label>
        <select id="sandbox-project" value={project} disabled={busy || active} onChange={event => {
          setProject(event.target.value); setJob(null); setPreview(null); setDiagnosis("");
        }}>
          {projects.length === 0 && <option value="">No projects found</option>}
          {projects.map(name => <option key={name} value={name}>{name}</option>)}
        </select>
        <button disabled={busy} onClick={() => void refresh()}><RefreshCw size={15}/> Refresh</button>
      </div>
      <div className={styles.row}>
        <label htmlFor="sandbox-command">Command</label>
        <select id="sandbox-command" value={preset} disabled={busy || active} onChange={event => {
          setPreset(event.target.value); setPreview(null);
        }}>
          {presets.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </div>
      <p className={styles.hint}>{presets.find(item => item.id === preset)?.description}</p>
      {needsTarget && <><label htmlFor="sandbox-target">Project-relative source file</label>
        <input id="sandbox-target" value={target} disabled={busy || active} onChange={event => {
          setTarget(event.target.value); setPreview(null);
        }} placeholder="hello.py" /></>}
      <button className={styles.primary} disabled={!health?.docker_ready || !project || busy || active} onClick={() => void prepare()}><Code2 size={16}/> Preview sandbox execution</button>
      {preview && <div className={styles.review}>
        <strong>2. Review before approval</strong>
        <p>Project: <code>{preview.project}</code> · {preview.source_files} approved source files ({preview.source_bytes} bytes)</p>
        <p>Docker image: <code>{preview.image}</code></p>
        <p>Command: <code>{preview.command}</code></p>
        <p className={styles.safety}>Internet disabled · Source read-only · 768 MB RAM · 1.5 CPUs · 60-second timeout · Non-root user</p>
        <button className={styles.primary} disabled={busy || active} onClick={() => void execute()}><Play size={16}/> Approve and run in Docker</button>
      </div>}
    </section>
    <section className={styles.panel}>
      <div className={styles.row}><h2>3. Execution output</h2>
        {job && <span className={styles.pill}>{job.status}{job.exit_code !== null ? ` · exit ${job.exit_code}` : ""}</span>}
      </div>
      {job ? <>
        <p className={styles.hint}><code>{job.command}</code> · {job.image}</p>
        <pre className={styles.output}>{job.output || (active ? "Running in Docker..." : "(No output)")}{job.truncated ? "\n[Output truncated]" : ""}</pre>
        <p className={styles.status}>{job.summary}</p>
        <div className={styles.row}>
          {active && <button disabled={busy} onClick={() => void cancel()}><CircleStop size={16}/> Stop container</button>}
          {!active && <button disabled={busy} onClick={() => void explain()}><WandSparkles size={16}/> Explain with local AI</button>}
          {!active && job.status === "completed" && <span className={styles.success}><CheckCircle2 size={16}/> Finished successfully</span>}
        </div>
        {diagnosis && <div className={styles.diagnosis}><strong>Local AI diagnosis</strong><pre>{diagnosis}</pre></div>}
      </> : <p className={styles.hint}>No sandbox run selected yet.</p>}
    </section>
    <section className={styles.panel}><h2>Previous runs</h2>
      {history.length === 0 ? <p className={styles.hint}>No saved sandbox runs yet.</p> :
        <ul className={styles.history}>{history.slice(0, 20).map(item => <li key={item.id}>
          <button onClick={() => void loadLog(item.id)}><span><strong>{item.command}</strong> · {item.status}</span>
            <small>{item.created_at.replace("T", " ").slice(0, 19)} UTC</small></button>
        </li>)}</ul>}
    </section>
    <div role="status" aria-live="polite" className={styles.status}>{status}</div>
  </div>;
}
