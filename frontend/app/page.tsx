import { ProjectOverview } from "@/components/project-overview";
import Link from "next/link";
import { ArrowUpRight, Box } from "lucide-react";

export default function Home() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          Project overview
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Open a project to inspect its current world version.
        </p>
      </header>
      <section className="atlas-entry">
        <div>
          <p className="eyebrow">Synthetic project · IFC4</p>
          <h2>
            <Box size={21} /> Project Atlas
          </h2>
          <p>
            Trace the UPS move from receiving to the plant room and inspect the
            planned partition.
          </p>
        </div>
        <Link className="action-link" href="/twin?example=atlas">
          Open Atlas twin <ArrowUpRight size={16} />
        </Link>
      </section>
      <ProjectOverview />
    </div>
  );
}
