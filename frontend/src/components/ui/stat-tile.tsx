import type { LucideIcon } from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/utils";

import { IconTile } from "./icon-tile";

/**
 * One figure at a glance: a tracked label, the value as a display figure (set by the caller from
 * an engine's value and shown as it is: it never counts up; AGENTS.md rule 1, ADR-0032) and an
 * optional line under it. `tone="brand"` sets the figure in the brand hue; `highlighted` is the
 * one tile that leads.
 */
function StatTile({
  label,
  value,
  hint,
  icon,
  tone = "default",
  highlighted = false,
  className,
  ...props
}: Omit<React.ComponentProps<"dl">, "children"> & {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon?: LucideIcon;
  tone?: "default" | "brand";
  highlighted?: boolean;
}) {
  return (
    <dl
      data-slot="stat-tile"
      data-highlighted={highlighted || undefined}
      className={cn(
        "@container flex flex-col gap-1.5 rounded-2xl border p-card text-card-foreground shadow-xs",
        highlighted ? "border-brand bg-brand-subtle" : "border-border bg-card",
        className,
      )}
      {...props}
    >
      <dt className="flex items-start justify-between gap-3">
        <span className="type-eyebrow pt-1 text-muted-foreground">{label}</span>
        {icon && <IconTile icon={icon} size="sm" />}
      </dt>
      <dd className={cn("type-display-fit", tone === "brand" && "text-figure")}>
        {value}
      </dd>
      {hint && <dd className="text-sm text-muted-foreground">{hint}</dd>}
    </dl>
  );
}

export { StatTile };
