import PerformanceWorkspace from "@/components/PerformanceWorkspace";

export const metadata = {
  title: "Stage 14 · GPU and Ollama Performance | LocalCodingAI",
  description: "Benchmark local coding model speed and observe RTX 3050 VRAM usage",
};

export default function PerformancePage() {
  return <PerformanceWorkspace />;
}
