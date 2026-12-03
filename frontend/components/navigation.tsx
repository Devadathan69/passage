"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { navigation } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Navigation() {
  return (
    <Suspense fallback={<NavigationList query="" />}>
      <ScopedNavigation />
    </Suspense>
  );
}

function ScopedNavigation() {
  const params = useSearchParams();
  const context = new URLSearchParams();
  for (const name of [
    "example",
    "file",
    "version",
    "project",
    "entity",
    "frame",
    "at",
    "run",
    "dataset",
    "source",
    "node",
    "view",
  ]) {
    const value = params.get(name);
    if (value) context.set(name, value);
  }
  return (
    <NavigationList query={context.size ? "?" + context.toString() : ""} />
  );
}

const datasetViews: Record<string, string> = { "/twin": "twin", "/graph": "graph", "/evidence": "sources" };

function NavigationList({ query }: { query: string }) {
  const pathname = usePathname();
  const context = new URLSearchParams(query);
  const datasetSelected = pathname === "/datasets" && context.has("dataset");
  return (
    <nav aria-label="Project workspace" className="overflow-x-auto">
      <ul className="flex w-max gap-1 px-4 pb-3 lg:w-auto lg:flex-col lg:px-3">
        {navigation.map(({ href, label, icon: Icon }) => {
          const current = pathname === href;
          const target = new URLSearchParams(context);
          const view = datasetSelected ? datasetViews[href] : undefined;
          if (view) target.set("view", view);
          if (!view && href !== "/datasets") {
            for (const name of ["dataset", "source", "node", "view"]) target.delete(name);
          }
          const destination = view ? "/datasets" : href;
          const suffix = href !== "/" && target.size ? `?${target}` : "";
          return (
            <li key={href}>
              <Link
                aria-current={current ? "page" : undefined}
                className={cn(
                  "flex min-h-10 items-center gap-2.5 whitespace-nowrap rounded-lg px-3 text-sm",
                  "text-muted-foreground hover:bg-muted hover:text-foreground",
                  "focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring",
                  current && "bg-muted font-medium text-primary",
                )}
                href={destination + suffix}
              >
                <Icon aria-hidden="true" className="shrink-0" size={16} />
                {href === "/procurement" ? "Procurement" : label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
