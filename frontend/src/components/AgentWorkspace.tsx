"use client";

import { useEffect, useState } from "react";
import { Bot, CircleStop, Code2, RefreshCw, Play, ShieldCheck, WandSparkles, Check } from "lucide-react";
import styles from "./AgentWorkspace.module.css";

type Step = { path: string; operation: "create" | "replace"; purpose: string };
type Preview = { path: string; operation: string; diff: string; expires_in_seconds: number };
type TestPreview = { command: string; image: string; source_files: number; expires_in_seconds: number };
type Job = { id: string; status: string; output: string; summary: string; exit_code: number | null };
type Task = {
  id: string; project: string; instruction: string; summary: string; steps: Step[]; index: number;
  status: string; updated_at: string; edits: Array<{ path: string; operation: string; backup: string | null }>;
  proposal: { path: string; operation: string } | null;
  edit_preview: Preview | null; test_preview: TestPreview | null; job: Job | null;
  repairs: number;
};
type History = Pick<Task, "id" | "project" | "instruction" | "status" | "updated_at">;

type ErrorData = { detail?: string; error?: string };
function errorMessage(error: unknown) { return error instanceof Error ? error.message : String(error); }

async function api<T>(path: string, payload?: object): Promise<T> {
  const response = await fetch(`/api/agent/${path}`, {
    method: payload === undefined ? "GET" : "POST", cache: "no-store",
    body: payload === undefined ? undefined : JSON.stringify(payload),
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
  });
  let data: unknown;
  try { data = await response.json(); }
  catch { throw new Error(`Unexpected server response: HTTP ${response.status}`); }
  if (!response.ok) {
    const err = data as ErrorData;
    throw new Error(err.detail ?? err.error ?? `HTTP ${response.status}`);
  }
  return data as T;
}

export default function AgentWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [instruction, setInstruction] = useState("Create a Python file hello_agent.py that defines an add(a, b) function and includes a main example.");
  const [tasks, setTasks] = useState<History[]>([]);
  const [task, setTask] = useState<Task | null>(null);
  const [preset, setPreset] = useState("python_syntax");
  const [target, setTarget] = useState("hello_agent.py");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("Create a task. Review each proposed file change before approval.");

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      void Promise.all([
        api<{ projects: string[] }>("projects"),
        api<{ tasks: History[] }>("tasks"),
      ]).then(([found, history]) => {
        setProjects(found.projects); setProject(found.projects[0] ?? ""); setTasks(history.tasks);
      }).catch(error => setMessage(`Connection error: ${errorMessage(error)}`));
    }, 0);
    return () => window.clearTimeout(timeout);
  }, []);

  useEffect(() => {
    if (task?.status !== "running_tests") return;
    const id = task.id;
    const timer = window.setInterval(() => {
      void api<Task>(`tasks/${id}`).then(setTask).catch(error => setMessage(`Polling failed: ${errorMessage(error)}`));
    }, 1200);
    return () => window.clearInterval(timer);
  }, [task?.id, task?.status]);

  async function reloadHistory() {
    const result = await api<{ tasks: History[] }>("tasks");
    setTasks(result.tasks);
  }

  async function start() {
    if (!project || instruction.trim().length < 8) return;
    setBusy(true); setTask(null); setMessage("Local model is planning and preparing a code diff...");
    try {
      const result = await api<Task>("tasks", { project, instruction: instruction.trim() });
      setTask(result);
      if (result.proposal?.path) setTarget(result.proposal.path);
      await reloadHistory();
      setMessage("Review the proposed changes. Nothing has been written yet.");
    } catch (error) { setMessage(`Planning failed: ${errorMessage(error)}`); }
    finally { setBusy(false); }
  }

  async function runAction(action: string, payload: object = {}, confirmText?: string) {
    if (!task || busy) return;
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(true); setMessage("Processing...");
    try {
      const result = await api<Task>(`tasks/${task.id}/${action}`, payload);
      setTask(result);
      if (result.proposal?.path) setTarget(result.proposal.path);
      await reloadHistory();
      setMessage(`Task status: ${result.status}`);
    } catch (error) { setMessage(`${action} failed: ${errorMessage(error)}`); }
    finally { setBusy(false); }
  }

  async function selectTask(id: string) {
    setBusy(true);
    try { const result = await api<Task>(`tasks/${id}`); setTask(result); setProject(result.project); }
    catch (error) { setMessage(`Unable to load task: ${errorMessage(error)}`); }
    finally { setBusy(false); }
  }

  const needsTarget = ["python_syntax", "python_run", "node_check", "node_run", "java_compile", "java_run"].includes(preset);
  const hasProposal = task?.status === "awaiting_edit_approval" && !!task.edit_preview;
  const canVerify = task?.status === "awaiting_test_selection" || task?.status === "awaiting_test_approval";

  return (
    <div className={styles.root}>
      <header className={styles.header}>
        <Bot size={32} />
        <div><h1>Engineering Agent</h1><p>Stage 8 · Local LangGraph workflow · Human approval for every file edit and Docker run</p></div>
      </header>
      <section className={styles.panel}>
        <h2>1. Describe the engineering task</h2>
        <div className={styles.row}>
          <label htmlFor="agent-project">Project</label>
          <select id="agent-project" value={project} disabled={busy} onChange={event => setProject(event.target.value)}>
            {projects.length === 0 && <option value="">No projects found</option>}
            {projects.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
          <button disabled={busy} onClick={() => { void api<{ projects: string[] }>("projects").then(data => setProjects(data.projects)).catch(e => setMessage(errorMessage(e))); }}><RefreshCw size={15}/> Refresh</button>
        </div>
        <label htmlFor="agent-task">What should the agent build or fix?</label>
        <textarea id="agent-task" rows={3} maxLength={3000} value={instruction} disabled={busy} onChange={event => setInstruction(event.target.value)} />
        <p className={styles.hint}>Start with small tasks (1–3 source files). Target directories must exist. Models can make mistakes—review all diffs.</p>
        <button className={styles.primary} disabled={busy || !project || instruction.trim().length < 8} onClick={() => void start()}><WandSparkles size={17}/> Plan and draft changes</button>
      </section>

      {task && <>
        <section className={styles.panel}>
          <div className={styles.row}><h2>2. Proposed plan</h2><span className={styles.pill}>{task.status.replaceAll("_", " ")}</span></div>
          <p>{task.summary}</p>
          <ol className={styles.steps}>{task.steps.map((step, i) => <li key={`${step.path}-${i}`}>
            <strong>{step.operation}</strong> <code>{step.path}</code> — {step.purpose}
            {i < task.index && <span className={styles.done}> <Check size={14}/> Applied</span>}
          </li>)}</ol>
          {task.edits.length > 0 && <p className={styles.hint}>Applied changes: {task.edits.length}. Backups of replaced files are handled by Stage 5.</p>}
          {task.status === "draft_error" && <button disabled={busy} onClick={() => void runAction("retry-draft")}><RefreshCw size={15}/> Retry next draft</button>}
        </section>
        {hasProposal && task.edit_preview && <section className={styles.panel}>
          <h2>3. Review source changes</h2>
          <p><code>{task.edit_preview.path}</code> · {task.edit_preview.operation}</p>
          <pre className={styles.diff}>{task.edit_preview.diff}</pre>
          <div className={styles.row}>
            <button className={styles.primary} disabled={busy} onClick={() => void runAction("approve-edit", {}, `Approve the proposed ${task.edit_preview?.operation} of ${task.edit_preview?.path}?\n\nThis will modify your project files.`)}><ShieldCheck size={16}/> Approve file change</button>
            <button disabled={busy} onClick={() => void runAction("refresh-edit")}><RefreshCw size={15}/> Refresh expired preview</button>
          </div>
        </section>}
        {canVerify && <section className={styles.panel}>
          <h2>4. Verify changes in Docker</h2>
          <p className={styles.hint}>Select a sandbox preset. Network disabled, source snapshot read-only, and Docker limits enforced by Stage 7.</p>
          <div className={styles.row}>
            <label htmlFor="agent-preset">Command</label>
            <select id="agent-preset" disabled={busy} value={preset} onChange={event => setPreset(event.target.value)}>
              <option value="python_syntax">Python syntax check</option><option value="pytest">Python tests</option><option value="python_run">Run Python file</option>
              <option value="node_check">JavaScript syntax check</option><option value="node_run">Run Node file</option>
              <option value="npm_test">npm test</option><option value="npm_build">npm build</option>
              <option value="java_compile">Compile Java</option><option value="java_run">Run Java source</option>
            </select>
          </div>
          {needsTarget && <><label htmlFor="agent-target">Project-relative file</label><input id="agent-target" disabled={busy} value={target} onChange={event => setTarget(event.target.value)} placeholder="hello_agent.py" /></>}
          <div className={styles.row}>
            <button disabled={busy} onClick={() => void runAction("prepare-test", { preset, target: needsTarget ? target.trim() : "" })}><Code2 size={15}/> Preview sandbox test</button>
            <button disabled={busy} onClick={() => void runAction("finish-unverified", {}, "End without running a test? This task will be marked UNVERIFIED.")}>Finish without verification</button>
          </div>
          {task.test_preview && <div className={styles.review}>
            <p><strong>Docker image:</strong> {task.test_preview.image}</p>
            <p><strong>Command:</strong> <code>{task.test_preview.command}</code></p>
            <p className={styles.hint}>Copied source files: {task.test_preview.source_files}</p>
            <div className={styles.row}>
              <button className={styles.primary} disabled={busy} onClick={() => void runAction("approve-test", {}, `Approve Docker execution?\n${task.test_preview?.command}`)}><Play size={16}/> Approve and run in Docker</button>
              <button disabled={busy} onClick={() => void runAction("refresh-test")}><RefreshCw size={15}/> Refresh preview</button>
            </div>
          </div>}
        </section>}
        {task.job && <section className={styles.panel}>
          <h2>5. Execution result</h2>
          <p className={styles.hint}>{task.job.summary} · {task.job.status} · Exit code: {task.job.exit_code ?? "pending"}</p>
          <pre className={styles.output}>{task.job.output || "No output available"}</pre>
          {task.status === "running_tests" && <button disabled={busy} onClick={() => void runAction("cancel-test", {}, "Stop the running Docker container?")}><CircleStop size={16}/> Stop container</button>}
          {task.status === "test_failed" && task.repairs < 2 && <button disabled={busy} onClick={() => void runAction("repair", {}, "Ask the local AI to propose a repair? File changes will still need your approval.")}><WandSparkles size={16}/> Propose repair ({task.repairs}/2)</button>}
          {task.status === "test_failed" && <button disabled={busy} onClick={() => void runAction("finish-unverified", {}, "Finish despite failed test? This task stays UNVERIFIED.")}>Finish unverified</button>}
          {task.status === "verified" && <p className={styles.success}><Check size={16}/> Selected Docker verification passed. Review the generated application manually too.</p>}
        </section>}
      </>}
      <section className={styles.panel}>
        <h2>Previous engineering tasks</h2>
        {tasks.length === 0 && <p className={styles.hint}>No saved tasks yet.</p>}
        <div className={styles.history}>{tasks.map(entry => <button key={entry.id} disabled={busy} onClick={() => void selectTask(entry.id)}>
          <strong>{entry.instruction.slice(0, 90)}</strong><small>{entry.project} · {entry.status.replaceAll("_", " ")}</small>
        </button>)}</div>
      </section>
      <p className={styles.status} role="status">{message}</p>
    </div>
  );
}
