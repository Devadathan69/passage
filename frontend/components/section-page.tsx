import { ProjectOperations } from "@/components/project-operations";
import { TwinWorkspace } from "@/features/viewer/workspace";
import { CapturePanel } from "@/features/capture/capture-panel";
import type { sections } from "@/lib/navigation";

type Section = (typeof sections)[number];

export function SectionPage({ section }: { section: Section }) {
  if (section.slug === "observations") return <CapturePanel />;
  if (section.slug === "settings" || section.slug === "activity")
    return <ProjectOperations section={section.slug} />;
  return <TwinWorkspace section={section.slug} />;
}
