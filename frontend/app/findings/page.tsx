import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("findings");

export const metadata = { title: section.label };

export default function FindingsPage() {
  return <SectionPage section={section} />;
}
