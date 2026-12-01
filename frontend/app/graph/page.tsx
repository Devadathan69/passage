import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("graph");

export const metadata = { title: section.label };

export default function DependencyGraphPage() {
  return <SectionPage section={section} />;
}
