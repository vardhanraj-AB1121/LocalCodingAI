"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import styles from "./PerformanceWorkspace.module.css";

type Profile = "fast" | "balanced" | "extended";
type Device = { name: string; total_mib: number; used_mib: number; free_mib: number; utilization_percent: number };
type Diagnostics = {
  ollama_connected: boolean; configured_model: string; model_installed: boolean;
  loaded_model: { name: string; size_vram_mib: number | null; context_length: number | null } | null;
  gpu: { available: boolean; reason?: string; devices?: Device[] };
  profiles: Record<Profile, { num_ctx: number; num_predict: number }>;
  note?: string; error?: string;
};
type Benchmark = {
  id: number; created_at: string; model: string; profile: Profile;
  repeats: number; context_tokens: number; max_output_tokens: number;
  mean_wall_seconds: number; mean_output_tokens_per_second: number;
  mean_first_run_load_seconds: number; output_tokens: number; prompt_tokens: number;
  gpu_before_mib: number | null; gpu_after_mib: number | null;
  note?: string;
};

async function api<T>(path: string, body?: unknown): Promise<T> {
  const isPost = body !== undefined;
  const response = await fetch(`/api/performance/${path}`, {
    method: isPost ? "POST" : "GET", cache: "no-store",
    headers: isPost ? { "Content-Type": "application/json" } : undefined,
    body: isPost ? JSON.stringify(body) : undefined,
  });
  const raw = await response.text();
  let data: { detail?: unknown } & Record<string, unknown>;
  try { data = JSON.parse(raw) as typeof data; } catch { data = { detail: raw }; }
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`);
  return data as T;
}

function fmt(number: number | null | undefined, digits = 1) {
  return typeof number === "number" && Number.isFinite(number) ? number.toFixed(digits) : "Unavailable";
}

export default function PerformanceWorkspace() {
  const [diag, setDiag] = useState<Diagnostics | null>(null);
  const [history, setHistory] = useState<Benchmark[]>([]);
  const [profile, setProfile] = useState<Profile>("fast");
  const [repeats, setRepeats] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [latest, setLatest] = useState<Benchmark | null>(null);

  useEffect(() => {
    let active = true;
    async function initialize() {
      const [diagnostics, records] = await Promise.allSettled([
        api<Diagnostics>("health"), api<{ history: Benchmark[] }>("history"),
      ]);
      if (!active) return;
      if (diagnostics.status === "fulfilled") setDiag(diagnostics.value);
      else setError(String(diagnostics.reason));
      if (records.status === "fulfilled") setHistory(records.value.history);
      else setError(String(records.reason));
    }
    void initialize();
    return () => { active = false; };
  }, []);

  const refresh = async () => {
    setBusy(true); setError("");
    try {
      const [diagnostics, records] = await Promise.all([
        api<Diagnostics>("health"), api<{ history: Benchmark[] }>("history"),
      ]);
      setDiag(diagnostics); setHistory(records.history);
    } catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  };

  const run = async (p: Profile) => {
    const result = await api<Benchmark>("benchmark", { profile: p, repeats });
    setLatest(result);
    setNotice(`Finished ${p} profile: ${fmt(result.mean_output_tokens_per_second, 2)} output tokens/s.`);
    const records = await api<{ history: Benchmark[] }>("history");
    setHistory(records.history);
  };

  const runOne = async () => {
    setBusy(true); setError(""); setNotice("");
    try { await run(profile); }
    catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  };

  const compare = async () => {
    setBusy(true); setError(""); setNotice("Comparing fast and balanced, one after the other.");
    try { await run("fast"); await run("balanced");
      setNotice("Fast and Balanced finished. Compare their results in the history table."); }
    catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  };

  const first = diag?.gpu.devices?.[0];
  const options = diag?.profiles[profile];

  return <main className={styles.page}>
    <nav className={styles.nav}>
      <Link href="/">← Chat</Link>
      <Link href="/context">Stage 13 Context</Link>
      <Link href="/builder">Stage 11 Builder</Link>
      <Link href="/repair">Stage 12 Repair</Link>
    </nav>
    <h1>Stage 14 · GPU and Local Model Performance</h1>
    <p className={styles.muted}>Run measured Ollama benchmarks on your laptop. This dashboard does not change other stages or execute generated code.</p>
    {error && <p className={styles.error} role="alert">{error}</p>}
    {notice && <p className={styles.notice} role="status">{notice}</p>}
    <section className={styles.panel}>
      <h2>1. GPU and model status</h2>
      <div className={styles.row}><button className={`${styles.button} ${styles.secondary}`} disabled={busy} onClick={() => { void refresh(); }}>Refresh status</button></div>
      <div className={styles.stats}>
        <div className={styles.stat}><span className={styles.kicker}>Ollama</span><strong>{!diag ? "Checking…" : diag.ollama_connected ? "Connected" : "Unavailable"}</strong></div>
        <div className={styles.stat}><span className={styles.kicker}>Configured model</span><strong style={{fontSize:15}}>{diag?.configured_model ?? "—"}</strong><span>{diag?.model_installed ? "Installed" : "Not confirmed"}</span></div>
        <div className={styles.stat}><span className={styles.kicker}>GPU used</span><strong>{first ? `${first.used_mib} MiB` : "Unavailable"}</strong><span>{first ? `of ${first.total_mib} MiB` : diag?.gpu.reason}</span></div>
        <div className={styles.stat}><span className={styles.kicker}>Loaded model VRAM estimate</span><strong>{fmt(diag?.loaded_model?.size_vram_mib)} MiB</strong><span>{diag?.loaded_model ? "Ollama /api/ps" : "Model not currently loaded"}</span></div>
      </div>
      {first && <p className={styles.muted}>NVIDIA GPU: {first.name} · Free {first.free_mib} MiB · Current utilization {first.utilization_percent}%</p>}
      {diag?.error && <p className={styles.warning}>{diag.error}</p>}
      <p className={styles.muted}>GPU used includes Windows, other applications and Ollama. VRAM values may differ from Ollama&apos;s model estimate.</p>
    </section>

    <section className={styles.panel}>
      <h2>2. Benchmark local coding model</h2>
      <p>Choose a profile. Start with <strong>Fast</strong> and <strong>Balanced</strong> on your 4 GB GPU. The same fixed coding prompt is used for fair comparison.</p>
      <div className={styles.row}>
        <label>Profile{" "}
          <select className={styles.select} disabled={busy} value={profile} onChange={e => setProfile(e.target.value as Profile)}>
            <option value="fast">Fast · 2048 context</option>
            <option value="balanced">Balanced · 4096 context</option>
            <option value="extended">Extended · 6144 context (may exceed VRAM)</option>
          </select>
        </label>
        <label>Samples{" "}
          <select className={styles.select} disabled={busy} value={repeats} onChange={e => setRepeats(Number(e.target.value))}>
            <option value={1}>1</option><option value={2}>2</option><option value={3}>3</option>
          </select>
        </label>
      </div>
      <p className={styles.muted}>Selected options: {options?.num_ctx ?? "—"} context tokens, {options?.num_predict ?? "—"} maximum output tokens.</p>
      {profile === "extended" && <p className={styles.warning}>The Extended profile may cause CPU offloading or out-of-memory errors. It is optional and not recommended as your first test.</p>}
      <div className={styles.row}>
        <button className={styles.button} disabled={busy || !diag?.ollama_connected || !diag?.model_installed} onClick={() => { void runOne(); }}>{busy ? "Running…" : "Run selected benchmark"}</button>
        <button className={`${styles.button} ${styles.secondary}`} disabled={busy || !diag?.ollama_connected || !diag?.model_installed} onClick={() => { void compare(); }}>Compare Fast + Balanced</button>
      </div>
      {latest && <div className={styles.stats}>
        <div className={styles.stat}><span className={styles.kicker}>Last profile</span><strong>{latest.profile}</strong></div>
        <div className={styles.stat}><span className={styles.kicker}>Output speed</span><strong>{fmt(latest.mean_output_tokens_per_second,2)} tok/s</strong></div>
        <div className={styles.stat}><span className={styles.kicker}>Average request time</span><strong>{fmt(latest.mean_wall_seconds,2)} s</strong></div>
        <div className={styles.stat}><span className={styles.kicker}>First load time</span><strong>{fmt(latest.mean_first_run_load_seconds,2)} s</strong></div>
      </div>}
      <p className={styles.muted}>These are <strong>performance measurements only</strong>. They do not prove generated Python code is correct. Use Stage 10 or Stage 12 tests for correctness.</p>
    </section>

    <section className={styles.panel}>
      <h2>3. Benchmark history</h2>
      {history.length === 0 ? <p className={styles.muted}>No benchmarks yet. Run Fast or Balanced above.</p> :
        <div className={styles.tableWrap}><table className={styles.table}><thead><tr><th>When</th><th>Profile</th><th>Speed (tokens/s)</th><th>Mean request (s)</th><th>Samples</th><th>GPU used before → after (MiB)</th></tr></thead><tbody>
          {history.map(row => <tr key={row.id}><td>{new Date(row.created_at).toLocaleString()}</td><td>{row.profile}</td><td>{fmt(row.mean_output_tokens_per_second,2)}</td><td>{fmt(row.mean_wall_seconds,2)}</td><td>{row.repeats}</td><td>{fmt(row.gpu_before_mib,0)} → {fmt(row.gpu_after_mib,0)}</td></tr>)}
        </tbody></table></div>}
      <p className={styles.muted}>Only summary metrics are saved in local SQLite; the benchmark prompt and generated responses are not saved.</p>
    </section>

    <section className={styles.panel}>
      <h2>4. Recommended next steps</h2>
      <p>Compare Fast against Balanced. If both stay on GPU and the larger context is useful, prefer Balanced for longer repository questions. If the larger profile becomes slower or moves work to CPU, use Fast for short requests.</p>
      <code className={styles.code}>nvidia-smi{"\n"}ollama ps</code>
      <p className={styles.muted}>These commands let you confirm GPU memory and loaded models independently in PowerShell. Settings are opt-in; no previous stages are changed.</p>
    </section>
  </main>;
}
