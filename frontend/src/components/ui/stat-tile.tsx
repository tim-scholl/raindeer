import type * as React from "react";

import { cn } from "@/lib/utils";

/**
 * One figure at a glance: a label, the value (a display figure, set by the caller from an engine's
 * value; AGENTS.md rule 1) and an optional line under it.
 */
function StatTile({
  label,
  value,
  hint,
  className,
  ...props
}: Omit<React.ComponentProps<"dl">, "children"> & {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
}) {
  return (
    <dl
      data-slot="stat-tile"
      className={cn(
        "flex flex-col gap-1 rounded-xl border border-border bg-card p-card text-card-foreground shadow-xs",
        className,
      )}
      {...props}
    >
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="font-heading text-3xl leading-tight font-medium tracking-tight">
        {value}
      </dd>
      {hint && <dd className="text-sm text-muted-foreground">{hint}</dd>}
    </dl>
  );
}

export { StatTile };
