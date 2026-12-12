import Link from "next/link";
import AutopilotWorkspace from "@/components/AutopilotWorkspace";

export const metadata = { title: "Autopilot | LocalCodingAI" };

export default function AutopilotPage() {
  return (
    <main style={{ maxWidth: 1120, margin: "0 auto", padding: "28px 24px 80px", minHeight: "100vh" }}>
      <nav style={{ display: "flex", flexWrap: "wrap", gap: 16, marginBottom: 24, fontSize: 13 }}>
        <Link href="/">← Chat</Link>
        <Link href="/agent">Stage 8 review mode</Link>
        <Link href="/sandbox">Docker sandbox</Link>
        <Link href="/files">File workspace</Link>
      </nav>
      <AutopilotWorkspace />
    </main>
  );
}
