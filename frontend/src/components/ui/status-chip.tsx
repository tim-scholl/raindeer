import {
  CircleAlert,
  CircleCheck,
  CircleDot,
  Info,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/utils";

export type StatusTone = "success" | "info" | "warning" | "danger" | "neutral";

// Each tone has its own icon as well as its colour: a state is never told by colour alone
// (WCAG 1.4.1, ADR-0031).
const tones: Record<StatusTone, { icon: LucideIcon; className: string }> = {
  success: {
    icon: CircleCheck,
    className: "bg-success text-success-foreground",
  },
  info: { icon: Info, className: "bg-info text-info-foreground" },
  warning: {
    icon: TriangleAlert,
    className: "bg-warning text-warning-foreground",
  },
  danger: { icon: CircleAlert, className: "bg-danger text-danger-foreground" },
  neutral: { icon: CircleDot, className: "bg-muted text-muted-foreground" },
};

/** A state in a word and an icon: "Due soon", "Paid", "Couldn't be read". */
function StatusChip({
  tone,
  className,
  children,
  ...props
}: React.ComponentProps<"span"> & { tone: StatusTone }) {
  const { icon: Icon, className: toneClass } = tones[tone];
  return (
    <span
      data-slot="status-chip"
      data-tone={tone}
      className={cn(
        "inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full py-1 pr-3 pl-2 text-xs font-semibold whitespace-nowrap ring-1 ring-current/15 ring-inset",
        toneClass,
        className,
      )}
      {...props}
    >
      <Icon aria-hidden className="size-3.5 shrink-0" />
      {children}
    </span>
  );
}

export { StatusChip };
