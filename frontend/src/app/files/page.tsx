import Link from "next/link";
import FileWorkspace from "@/components/FileWorkspace";

export const metadata = {
  title: "File Workspace | LocalCodingAI",
};

export default function FilesPage() {
  return (
    <main style={{ maxWidth: 1100, margin: "0 auto", padding: "28px 20px 70px" }}>
      <nav style={{ display: "flex", gap: 20, marginBottom: 24, fontSize: 13 }}>
        <Link href="/">← Chat</Link>
        <Link href="/repository">Repository intelligence</Link>
      </nav>
      <FileWorkspace />
    </main>
  );
}
