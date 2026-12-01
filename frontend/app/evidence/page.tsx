import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("evidence");

export const metadata = { title: section.label };

export default function EvidencePage() {
  return <SectionPage section={section} />;
}
