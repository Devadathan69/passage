import { SectionPage } from "@/components/section-page";
import { workspaceSection } from "@/lib/navigation";

const section = workspaceSection("settings");

export const metadata = { title: section.label };

export default function SettingsPage() {
  return <SectionPage section={section} />;
}
