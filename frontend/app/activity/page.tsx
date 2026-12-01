import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("activity");

export const metadata = { title: section.label };

export default function AgentActivityPage() {
  return <SectionPage section={section} />;
}
