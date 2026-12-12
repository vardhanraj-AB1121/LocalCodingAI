import RepairWorkspace from "@/components/RepairWorkspace";

export const metadata = {
  title: "Stage 12 Self-Repair — LocalCodingAI",
  description: "Bounded Docker-verified repair of selected Python source files",
};

export default function RepairPage() {
  return <RepairWorkspace />;
}
