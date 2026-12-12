import Link from "next/link";
import TerminalWorkspace from "@/components/TerminalWorkspace";

export const metadata = { title: "Terminal & Debugging | LocalCodingAI" };

export default function TerminalPage() {
  return (
    <main style={{ maxWidth: 1100, margin: "0 auto", padding: "28px 20px 70px" }}>
      <nav style={{ display: "flex", gap: 20, marginBottom: 24, fontSize: 13, flexWrap: "wrap" }}>
        <Link href="/">← Chat</Link>
        <Link href="/repository">Repository</Link>
        <Link href="/files">File workspace</Link>
      </nav>
      <TerminalWorkspace />
    </main>
  );
}
