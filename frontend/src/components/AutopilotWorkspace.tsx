"use client";

import { useEffect, useState } from "react";
import styles from "./AutopilotWorkspace.module.css";

type Step = { path: string; operation: string; purpose: string };
type Event = { at: string; message: string };
type Job = { status: string; summary?: string; exit_code: number | null; output: string };
type Task = {
  id: string; status: string; summary: string; steps: Step[]; index: number;
  edits: { path: string; operation: string; backup?: string | null }[];
  repairs: number; proposal: { path?: string; operation?: string };
  diff: string; job?: Job | null;
};
type Run = {
  id: string; project: string; instruction: string; status: string; note: string;
  test_preset: string; test_target: string; reviewed_fingerprint: string;
  granted: boolean; events: Event[]; task: Task;
  limits: { files: number; edits: number; repairs: number; max_edit_bytes: number };
};
type History = { id: string; project: string; instruction: string; status: string; updated_at: string };

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
async function api<T>(path: string, payload?: object): Promise<T> {
  const response = await fetch(`/api/autopilot/${path}`, {
    method: payload === undefined ? "GET" : "POST",
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const raw = await response.text();
  let parsed: { detail?: string; error?: string } = {};
  try { parsed = JSON.parse(raw); } catch { /* show status if response is not JSON */ }
  if (!response.ok) throw new Error(parsed.detail ?? parsed.error ?? `HTTP ${response.status}`);
  return parsed as T;
}

const presets = [
  ["python_syntax", "Python syntax check"], ["pytest", "Python tests"],
  ["python_run", "Run Python file"], ["node_check", "Check JavaScript syntax"],
  ["node_run", "Run Node.js file"], ["npm_test", "npm test (offline)"],
  ["npm_build", "npm build (offline)"], ["java_compile", "Compile Java"],
  ["java_run", "Run Java file"],
];
const targetPresets = new Set(["python_syntax", "python_run", "node_check", "node_run", "java_compile", "java_run"]);

export default function AutopilotWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [instruction, setInstruction] = useState("");
  const [preset, setPreset] = useState("python_syntax");
  const [target, setTarget] = useState("hello_agent.py");
  const [run, setRun] = useState<Run | null>(null);
  const [history, setHistory] = useState<History[]>([]);
  const [busy, setBusy] = useState(false);
  const [ack, setAck] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      void Promise.all([api<{ projects: string[] }>("projects"), api<{ runs: History[] }>("runs")])
        .then(([p, r]) => { setProjects(p.projects); setProject(prev => prev || p.projects[0] || ""); setHistory(r.runs); })
        .catch(error => setMessage(`Cannot load Stage 9: ${errorText(error)}`));
    }, 0);
    return () => window.clearTimeout(timeout);
  }, []);

  useEffect(() => {
    if (!run || !["running", "cancel_requested"].includes(run.status)) return;
    const id = run.id;
    const timer = window.setInterval(() => {
      void api<Run>(`runs/${id}`).then(setRun).catch(error => setMessage(`Status update failed: ${errorText(error)}`));
    }, 1500);
    return () => window.clearInterval(timer);
  }, [run]);

  async function refreshHistory() {
    const data = await api<{ runs: History[] }>("runs");
    setHistory(data.runs);
  }

  async function plan() {
    if (busy || !project || instruction.trim().length < 8) return;
    setBusy(true); setRun(null); setAck(false);
    setMessage("The local model is preparing a bounded plan and first code diff...");
    try {
      const result = await api<Run>("runs", {
        project, instruction: instruction.trim(), test_preset: preset,
        test_target: targetPresets.has(preset) ? target.trim() : "",
      });
      setRun(result);
      await refreshHistory();
      setMessage("Review the proposed file changes and the limited automation scope below.");
    } catch (error) { setMessage(`Planning failed: ${errorText(error)}`); }
    finally { setBusy(false); }
  }

  async function action(name: "authorize" | "cancel" | "rearm") {
    if (busy || !run) return;
    if (name === "authorize" && !ack) return;
    if (name === "authorize" && !window.confirm(`Authorize up to ${run.limits.edits} edits in ${run.project}, with one selected Docker test and up to ${run.limits.repairs} repairs? No deletes or host commands.`)) return;
    if (name === "cancel" && !window.confirm("Stop this run? Already-applied changes will stay in the project.")) return;
    setBusy(true);
    try {
      const result = await api<Run>(`runs/${run.id}/${name}`, name === "authorize"
        ? { reviewed_fingerprint: run.reviewed_fingerprint, scope_acknowledged: true }
        : {});
      setRun(result); setAck(false); setMessage(result.note); await refreshHistory();
    } catch (error) { setMessage(`${name} failed: ${errorText(error)}`); }
    finally { setBusy(false); }
  }

  async function openRun(id: string) {
    setBusy(true); setAck(false);
    try {
      const result = await api<Run>(`runs/${id}`);
      setRun(result); setProject(result.project); setMessage(result.note);
    } catch (error) { setMessage(`Cannot open run: ${errorText(error)}`); }
    finally { setBusy(false); }
  }

  const isReview = run?.status === "awaiting_scope_approval";
  const isActive = run?.status === "running" || run?.status === "cancel_requested";

  return <div className={styles.root}>
    <header className={styles.header}>
      <h1>Autonomous Engineering Agent</h1>
      <p>Stage 9 · One scoped approval → bounded edits → Docker verification → up to two repairs</p>
    </header>

    <section className={styles.panel}>
      <h2>1. Define your task</h2>
      <div className={styles.row}>
        <label htmlFor="autopilot-project">Project</label>
        <select id="autopilot-project" disabled={busy} value={project} onChange={e => setProject(e.target.value)}>
          {projects.length === 0 && <option value="">No projects found</option>}
          {projects.map(p => <option key={p} value={p}>{p}</option>)}
        </select>
        <button disabled={busy} onClick={() => void api<{ projects: string[] }>("projects").then(v => setProjects(v.projects)).catch(e => setMessage(errorText(e)))}>Refresh projects</button>
      </div>
      <label htmlFor="autopilot-instruction">What should LocalCodingAI build or fix?</label>
      <textarea id="autopilot-instruction" value={instruction} maxLength={3000} disabled={busy} onChange={e => setInstruction(e.target.value)} placeholder="Create a Python function in hello_agent.py that prints a greeting..." />
      <div className={styles.row}>
        <label htmlFor="autopilot-preset">Docker test</label>
        <select id="autopilot-preset" value={preset} disabled={busy} onChange={e => setPreset(e.target.value)}>
          {presets.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        {targetPresets.has(preset) && <>
          <label htmlFor="autopilot-target">Target file</label>
          <input id="autopilot-target" value={target} disabled={busy} onChange={e => setTarget(e.target.value)} placeholder="hello_agent.py" />
        </>}
      </div>
      <p className={styles.muted}>Start with an existing project whose parent directories already exist. Stage 9 reuses Stage 8&apos;s 1–3 file planner, then safely automates subsequent steps.</p>
      <button className={styles.primary} disabled={busy || !project || instruction.trim().length < 8} onClick={() => void plan()}>{busy ? "Working..." : "Plan and preview — no changes yet"}</button>
    </section>

    {run && <>
      <section className={styles.panel}>
        <div className={styles.row}><h2>2. Planned run</h2><span className={styles.badge}>{run.status.replaceAll("_", " ")}</span></div>
        <p className={styles.muted}>{run.task.summary}</p>
        <ol className={styles.list}>{run.task.steps.map((s, i) => <li key={`${s.path}-${i}`}><strong>{s.operation}</strong> <code>{s.path}</code> — {s.purpose}</li>)}</ol>
        <p className={styles.muted}>Project: <code>{run.project}</code> · Verification: <code>{run.test_preset}</code> {run.test_target && <code>{run.test_target}</code>}</p>
        <p className={styles.muted}>Applied edits: {run.task.edits.length} · Repair attempts: {run.task.repairs}/{run.limits.repairs}</p>
        {run.task.diff && <><h2>Initial code diff / current proposal</h2><pre>{run.task.diff}</pre></>}
        {isReview && <>
          <div className={styles.check}>
            <input id="autopilot-ack" type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />
            <label htmlFor="autopilot-ack">I authorize this one run to create or replace up to {run.limits.edits} source files/versions inside <strong>{run.project}</strong>, without asking again for each edit, and to execute the selected Docker preset (no network, no host shell) up to {run.limits.repairs + 1} times. I understand that replacements create backups, changes remain after cancellation, and I must review the final result.</label>
          </div>
          <button className={styles.primary} disabled={busy || !ack} onClick={() => void action("authorize")}>Authorize bounded autonomous run</button>
        </>}
        {isActive && <div className={styles.row}><span className={styles.warning}>Running with the approved project scope</span><button className={styles.danger} disabled={busy || run.status === "cancel_requested"} onClick={() => void action("cancel")}>Stop run</button></div>}
        {["paused_restart", "needs_review"].includes(run.status) && <div className={styles.row}>
          <span className={styles.warning}>Run stopped; no additional changes will occur without reauthorization.</span>
          <button disabled={busy} onClick={() => void action("rearm")}>Prepare manual resume</button>
          <button className={styles.danger} disabled={busy} onClick={() => void action("cancel")}>Close run</button>
        </div>}
        {run.status === "verified" && <p className={styles.success}>Selected Docker check passed. This is not proof that the whole project is bug-free.</p>}
        <p className={styles.muted}>{run.note}</p>
      </section>
      {run.task.job && <section className={styles.panel}>
        <h2>3. Docker verification</h2>
        <p className={styles.muted}>{run.task.job.summary} · {run.task.job.status} · Exit code: {run.task.job.exit_code ?? "pending"}</p>
        <pre>{run.task.job.output || "No output yet"}</pre>
      </section>}
      <section className={styles.panel}>
        <h2>4. Timeline</h2>
        <ol className={styles.events}>{run.events.map((e, i) => <li key={`${e.at}-${i}`}>{e.message}</li>)}</ol>
        <div className={styles.row}><button disabled={busy} onClick={() => void openRun(run.id)}>Refresh run</button><a href="/agent" className={styles.muted}>Open supervised Stage 8</a></div>
      </section>
    </>}

    <section className={styles.panel}>
      <h2>Previous Stage 9 runs</h2>
      {history.length === 0 && <p className={styles.muted}>No runs recorded yet.</p>}
      <div className={styles.history}>{history.map(item => <button key={item.id} disabled={busy} onClick={() => void openRun(item.id)}>
        <strong>{item.instruction.slice(0, 95)}</strong><span className={styles.muted}>{item.project} · {item.status.replaceAll("_", " ")}</span>
      </button>)}</div>
    </section>
    <p role="status" className={styles.status}>{message}</p>
  </div>;
}
