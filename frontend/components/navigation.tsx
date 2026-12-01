"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { navigation } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Navigation() {
  const pathname = usePathname();
  return (
    <nav aria-label="Project workspace" className="overflow-x-auto">
      <ul className="flex w-max gap-1 px-4 pb-3 lg:w-auto lg:flex-col lg:px-3">
        {navigation.map(({ href, label, icon: Icon }) => (
          <li key={href}>
            <Link
              aria-current={pathname === href ? "page" : undefined}
              className={cn(
                "flex min-h-10 items-center gap-2.5 whitespace-nowrap rounded-lg px-3 text-sm",
                "text-muted-foreground hover:bg-muted hover:text-foreground",
                "focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring",
                pathname === href && "bg-muted font-medium text-primary",
              )}
              href={href}
            >
              <Icon aria-hidden="true" size={16} />
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
