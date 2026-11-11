import type { LucideIcon } from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/utils";

/** What's missing, why, and the one next step. */
function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  level = 2,
  className,
  ...props
}: Omit<React.ComponentProps<"div">, "title"> & {
  icon: LucideIcon;
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  level?: 2 | 3;
}) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <div
      data-slot="empty-state"
      className={cn(
        "flex flex-col items-center gap-3 rounded-xl border border-dashed border-border px-card py-10 text-center",
        className,
      )}
      {...props}
    >
      <span className="flex size-12 items-center justify-center rounded-full bg-brand-subtle text-brand-subtle-foreground">
        <Icon aria-hidden className="size-6" />
      </span>
      <Heading className="font-heading text-xl font-medium tracking-tight">
        {title}
      </Heading>
      {description && (
        <p className="max-w-prose text-sm text-muted-foreground">
          {description}
        </p>
      )}
      {action && <div className="pt-1">{action}</div>}
    </div>
  );
}

export { EmptyState };
