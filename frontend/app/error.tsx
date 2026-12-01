"use client";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <Card aria-label="Workspace error">
      <p role="alert" className="mb-3 text-sm text-destructive">The workspace could not load.</p>
      <Button onClick={reset}>Try again</Button>
    </Card>
  );
}
