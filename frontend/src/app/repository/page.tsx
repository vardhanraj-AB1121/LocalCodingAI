import Link from "next/link";
import RepositoryPanel from "@/components/RepositoryPanel";

export const metadata = { title: "Repository Intelligence | LocalCodingAI" };

export default function RepositoryPage() {
  return (
    <main style={{ padding: "22px 20px", maxWidth: 1140, margin: "0 auto" }}>
      <nav style={{ marginBottom: 24 }}>
        <Link href="/" style={{ color: "#8bc7ff", textDecoration: "none" }}>← Back to LocalCodingAI chat</Link>
      </nav>
      <RepositoryPanel />
    </main>
  );
}
