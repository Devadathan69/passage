import { WorkspaceState } from "@/components/workspace-state";
import type { sections } from "@/lib/navigation";

type Section = (typeof sections)[number];

export function SectionPage({ section }: { section: Section }) {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{section.label}</h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">
          {section.description}
        </p>
      </header>
      <WorkspaceState title="Planned capability">{section.empty}</WorkspaceState>
    </div>
  );
}
