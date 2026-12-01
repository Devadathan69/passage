import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("observations");

export const metadata = { title: section.label };

export default function ObservationsPage() {
  return <SectionPage section={section} />;
}
