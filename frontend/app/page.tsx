import { ProjectOverview } from "@/components/project-overview";

export default function Home() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Project overview</h1>
        <p className="mt-2 text-sm text-muted-foreground">Open a project to inspect its current world version.</p>
      </header>
      <ProjectOverview />
    </div>
  );
}
