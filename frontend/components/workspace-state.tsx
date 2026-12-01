import { CircleHelp } from "lucide-react";
import { Card } from "@/components/ui/card";

export function WorkspaceState({ title, children }: { title: string; children: string }) {
  return (
    <Card className="border-dashed">
      <div className="flex items-start gap-3">
        <CircleHelp aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground" size={18} />
        <div>
          <h2 className="text-sm font-semibold">{title}</h2>
          <p className="mt-1 max-w-xl text-sm leading-relaxed text-muted-foreground">{children}</p>
        </div>
      </div>
    </Card>
  );
}
