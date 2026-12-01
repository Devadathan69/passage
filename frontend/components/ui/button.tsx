import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Button({ className, type = "button", ...props }: ComponentProps<"button">) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-border",
        "bg-muted px-3 text-sm font-medium hover:border-primary focus-visible:outline-2",
        "focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none",
        "disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}
