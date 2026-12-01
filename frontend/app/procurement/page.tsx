import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("procurement");

export const metadata = { title: section.label };

export default function ProcurementPage() {
  return <SectionPage section={section} />;
}
