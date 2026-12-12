import Link from "next/link";
import AgentWorkspace from "@/components/AgentWorkspace";

export const metadata = { title: "Engineering Agent | LocalCodingAI" };

export default function AgentPage() {
  return (
    <main style={{ maxWidth: 1120, margin: "0 auto", padding: "28px 20px 80px" }}>
      <nav style={{ display: "flex", flexWrap: "wrap", gap: 20, marginBottom: 28, fontSize: 13 }}>
        <Link href="/">← Chat</Link>
        <Link href="/repository">Repository</Link>
        <Link href="/files">File workspace</Link>
        <Link href="/sandbox">Docker sandbox</Link>
        <Link href="/terminal">Terminal (host)</Link>
      </nav>
      <AgentWorkspace />
    </main>
  );
}
