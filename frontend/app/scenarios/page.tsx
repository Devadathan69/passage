import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("scenarios");

export const metadata = { title: section.label };

export default function ScenariosPage() {
  return <SectionPage section={section} />;
}
