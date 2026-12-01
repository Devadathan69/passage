import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("twin");

export const metadata = { title: section.label };

export default function DigitalTwinPage() {
  return <SectionPage section={section} />;
}
