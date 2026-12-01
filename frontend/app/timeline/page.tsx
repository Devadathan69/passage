import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("timeline");

export const metadata = { title: section.label };

export default function ConstructionTimelinePage() {
  return <SectionPage section={section} />;
}
