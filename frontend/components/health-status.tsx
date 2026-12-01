"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, LoaderCircle, Unplug } from "lucide-react";
import { api } from "@/lib/api/client";

export function HealthStatus() {
  const status = useQuery({
    queryKey: ["backend-status"],
    queryFn: async ({ signal }) => {
      const live = await api.health(signal);
      if (live.status !== "ok") throw new Error("The API liveness response was unexpected.");
      try {
        return (await api.readiness(signal)).status === "ready" ? "ready" : "starting";
      } catch {
        return "starting";
      }
    },
    refetchInterval: 15_000,
  });

  const state = status.isPending
    ? { label: "Checking backend", Icon: LoaderCircle, color: "text-muted-foreground" }
    : status.isError
      ? { label: "Backend unreachable", Icon: Unplug, color: "text-destructive" }
      : status.data === "ready"
        ? { label: "Backend ready", Icon: CircleCheck, color: "text-primary" }
        : { label: "Backend dependencies unavailable", Icon: CircleAlert, color: "text-warning" };

  return (
    <span className={`inline-flex items-center gap-2 text-xs font-medium ${state.color}`} role="status">
      <state.Icon aria-hidden="true" size={15} />
      {state.label}
    </span>
  );
}
