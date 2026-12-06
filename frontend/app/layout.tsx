import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { HealthStatus } from "@/components/health-status";
import { Navigation } from "@/components/navigation";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "PASSAGE", template: "%s | PASSAGE" },
  description: "Compare building models, schedules and supplier updates to see what blocks construction work and which changes could keep it on track.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <a
            className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-primary
                       focus:p-3 focus:text-primary-foreground"
            href="#main"
          >
            Skip to content
          </a>
          <div className="mx-auto grid min-h-screen w-full grid-cols-[minmax(0,1fr)] lg:grid-cols-[14.75rem_minmax(0,1fr)]">
            <aside className="min-w-0 border-b border-border bg-card lg:border-r lg:border-b-0">
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-5 lg:block lg:py-7">
                <Link className="text-base font-semibold tracking-[0.12em]" href="/">
                  PASSAGE
                </Link>
                <div className="lg:hidden"><HealthStatus /></div>
              </div>
              <Navigation />
            </aside>
            <div className="min-w-0">
              <header className="hidden min-h-16 items-center justify-between border-b border-border px-8 lg:flex">
                <p className="text-sm text-muted-foreground">The Living Reasoning Twin</p>
                <HealthStatus />
              </header>
              <main className="mx-auto max-w-6xl px-5 py-8 sm:px-8 lg:py-8" id="main">
                {children}
              </main>
            </div>
          </div>
        </Providers>
      </body>
    </html>
  );
}
