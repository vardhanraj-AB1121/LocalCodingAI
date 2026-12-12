"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import styles from "./ControlWorkspace.module.css";

type Check = { id: string; label: string; status: "pass" | "warn" | "fail" | "manual" | "info"; detail: string };
type Feature = { id: string; title: string; stage: string; ui: string; api: string; registered: boolean };
type Report = {
  stage: number; mode: string; configured_model: string;
  features: Feature[]; checks: Check[];
  ollama: { connected: boolean; model_installed: boolean; detail: string };
  docker: { available: boolean; detail: string };
  summary: { pass: number; warn: number; fail: number; manual: number };
  limits: string[];
};

const WORKFLOW = [
  { title: "1. Understand", description: "Chat, inspect the repository, and record architecture decisions.", links: [{ label: "Chat", href: "/" }, { label: "Repository", href: "/repository" }, { label: "Context", href: "/context" }] },
  { title: "2. Build", description: "Create a review-first project plan and approve changes before they run.", links: [{ label: "Builder", href: "/builder" }, { label: "Files", href: "/files" }] },
  { title: "3. Verify and repair", description: "Run Docker tests; authorize bounded self-repair if functional tests fail.", links: [{ label: "Docker Sandbox", href: "/sandbox" }, { label: "Self-Repair", href: "/repair" }] },
  { title: "4. Optimize", description: "Review persistent project context and measured Ollama performance.", links: [{ label: "Context", href: "/context" }, { label: "Performance", href: "/performance" }] },
];

const MANUAL = [
  { id: "backend", text: "Entire backend pytest suite passes" },
  { id: "frontend", text: "Frontend typecheck, lint and build pass" },
  { id: "ports", text: "Ports 3000, 8000 and 11434 listen only on localhost" },
  { id: "sandbox", text: "Docker sandbox blocks unsafe paths and leaves no running demo containers" },
  { id: "approvals", text: "Stage 5/11/12 still require explicit edit approvals" },
  { id: "backup", text: "Local SQLite backup created and stored safely" },
  { id: "workflow", text: "Completed a full build → Docker tests → repair → context workflow" },
];

function checkLabel(status: Check["status"]) {
  return ({ pass: "PASS", warn: "REVIEW", fail: "FAIL", manual: "MANUAL", info: "INFO" })[status];
}

export default function ControlWorkspace() {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [manual, setManual] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const response = await fetch("/api/control/report", { cache: "no-store" });
        const data = await response.json() as Report & { detail?: string };
        if (!response.ok) throw new Error(data.detail ?? `HTTP ${response.status}`);
        if (active) setReport(data);
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : String(cause));
      }
    }
    void initialize();
    return () => { active = false; };
  }, []);

  async function refresh() {
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/control/report", { cache: "no-store" });
      const data = await response.json() as Report & { detail?: string };
      if (!response.ok) throw new Error(data.detail ?? `HTTP ${response.status}`);
      setReport(data);
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  function copyReport() {
    if (!report) return;
    const summary = [
      `LocalCodingAI Stage 15 — ${report.mode}`,
      `Model: ${report.configured_model}`,
      `Module APIs registered: ${report.features.filter(f => f.registered).length}/${report.features.length}`,
      ...report.checks.map(c => `[${checkLabel(c.status)}] ${c.label}: ${c.detail}`),
      ...MANUAL.map(c => `[${manual.includes(c.id) ? "USER CHECKED" : "NOT CHECKED"}] ${c.text}`),
      "Note: user checkboxes are self-reported; this report is not an exhaustive security review.",
    ].join("\n");
    void navigator.clipboard.writeText(summary).catch(() => setError("Copy failed; review browser clipboard permissions."));
  }

  const readyToReview = !!report && report.summary.fail === 0 && report.summary.warn === 0
    && report.features.every(f => f.registered) && manual.length === MANUAL.length;

  return (
    <main className={styles.page}>
      <nav className={styles.nav}>
        <Link href="/">← Chat</Link><Link href="/builder">Builder</Link><Link href="/repair">Self-Repair</Link>
        <Link href="/context">Context</Link><Link href="/performance">Performance</Link>
      </nav>
      <p className={styles.eyebrow}>LOCALCODINGAI • STAGE 15</p>
      <h1>Final Control Center</h1>
      <p className={styles.intro}>One place to check local services, inspect integrations, and verify release readiness. No files, model settings, or code are changed by this page.</p>

      <section className={styles.section}>
        <div className={styles.heading}><h2>1. System health</h2><button type="button" onClick={() => void refresh()} disabled={busy}>{busy ? "Checking…" : "Refresh checks"}</button></div>
        {error && <p className={styles.error} role="alert">{error}</p>}
        {report ? <>
          <div className={styles.metrics}>
            <div className={styles.metric}><span>Ollama</span><strong>{report.ollama.connected ? "Connected" : "Offline"}</strong><small>{report.configured_model} · {report.ollama.model_installed ? "installed" : "not verified"}</small></div>
            <div className={styles.metric}><span>Docker Linux</span><strong>{report.docker.available ? "Available" : "Needs attention"}</strong><small>{report.docker.detail}</small></div>
            <div className={styles.metric}><span>Registered modules</span><strong>{report.features.filter(f => f.registered).length}/{report.features.length}</strong><small>Availability is not a functionality test</small></div>
          </div>
          <div className={styles.chips}>
            <span>{report.summary.pass} automatic passes</span><span>{report.summary.warn} warnings</span>
            <span>{report.summary.fail} failed checks</span><span>{report.summary.manual} manual reviews</span>
          </div>
        </> : !error && <p>Checking localhost services…</p>}
      </section>

      <section className={styles.section}>
        <h2>2. Integrated coding workflow</h2>
        <p>Each stage retains its existing preview and approval policy. Use these links in order.</p>
        <div className={styles.workflow}>
          {WORKFLOW.map(item => <article className={styles.workflowCard} key={item.title}>
            <h3>{item.title}</h3><p>{item.description}</p>
            <div className={styles.links}>{item.links.map(link => <Link key={link.href} href={link.href}>{link.label} ↗</Link>)}</div>
          </article>)}
        </div>
        <h3 className={styles.subhead}>API registrations</h3>
        <div className={styles.features}>
          {report?.features.map(item => <div key={item.id} className={styles.feature}>
            <Link href={item.ui}>{item.title}</Link><span>Stage {item.stage}</span>
            <strong className={item.registered ? styles.ok : styles.warn}>{item.registered ? "Registered" : "Missing"}</strong>
          </div>)}
          {!report && <p>Integration status appears after health checks.</p>}
        </div>
        <p className={styles.small}>Stage 10 evaluation is a local command-line suite. It is not a web API and is checked through the test instructions below.</p>
      </section>

      <section className={styles.section}>
        <h2>3. Local security audit</h2>
        <p>These checks highlight possible issues; they do not replace the manual security regression tests.</p>
        <div className={styles.audit}>
          {report?.checks.map(check => <div className={styles.auditRow} key={check.id}>
            <span className={`${styles.tag} ${styles[check.status]}`}>{checkLabel(check.status)}</span>
            <div><strong>{check.label}</strong><p>{check.detail}</p></div>
          </div>)}
        </div>
      </section>

      <section className={styles.section}>
        <h2>4. Final release checklist</h2>
        <p>Tick an item only after confirming it on your laptop. These checks are not executed automatically.</p>
        <div className={styles.checklist}>
          {MANUAL.map(item => <label key={item.id} className={styles.checkItem}>
            <input type="checkbox" checked={manual.includes(item.id)} onChange={event => {
              const checked = event.target.checked;
              setManual(prev => checked ? [...prev, item.id] : prev.filter(value => value !== item.id));
            }}/><span>{item.text}</span>
          </label>)}
        </div>
        <p className={styles.result}>{readyToReview ? "All listed checks reviewed — candidate for personal local use." : "Not yet fully verified. Finish manual checks and resolve reported warnings."}</p>
        <div className={styles.actions}><button type="button" onClick={copyReport} disabled={!report}>Copy readiness report</button></div>
        <p className={styles.small}>Checkboxes reset on browser reload. This interface does not certify production security, nor does it make the application suitable for public hosting.</p>
      </section>
    </main>
  );
}
