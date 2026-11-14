import type { LucideIcon } from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/utils";

import { IconTile, type IconTileTone } from "./icon-tile";

/**
 * A surface on the ground. `interactive` lifts on hover with a brand-tinted border and shadow, for
 * a card that is one link or button;
 * `highlighted` marks the one card that leads (the next step, the selected entry) with a brand
 * border on the brand-subtle ground (ADR-0032).
 */
function Card({
  className,
  interactive = false,
  highlighted = false,
  ...props
}: React.ComponentProps<"div"> & {
  interactive?: boolean;
  highlighted?: boolean;
}) {
  return (
    <div
      data-slot="card"
      data-highlighted={highlighted || undefined}
      className={cn(
        "flex flex-col rounded-2xl border text-card-foreground shadow-xs",
        highlighted ? "border-brand bg-brand-subtle" : "border-border bg-card",
        interactive && "motion-lift lift-brand",
        className,
      )}
      {...props}
    />
  );
}

/**
 * A card's head (ADR-0032): an icon on a tinted square, a short tracked line above the title, the
 * title, and what stands beside it (a link, a count).
 */
function CardHead({
  icon,
  tone,
  eyebrow,
  title,
  level = 2,
  titleId,
  titleRef,
  aside,
  className,
  ...props
}: Omit<React.ComponentProps<"div">, "title"> & {
  icon?: LucideIcon;
  tone?: IconTileTone;
  eyebrow?: React.ReactNode;
  title: React.ReactNode;
  level?: 2 | 3;
  /** The heading's id, for a section the card is (`aria-labelledby`). */
  titleId?: string;
  /** Lets a script move the focus to the title (a control in the card that leaves the page). */
  titleRef?: React.Ref<HTMLHeadingElement>;
  aside?: React.ReactNode;
}) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <div
      data-slot="card-head"
      className={cn("flex items-start gap-3 px-card pt-card", className)}
      {...props}
    >
      {icon && <IconTile icon={icon} tone={tone} />}
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        {eyebrow && (
          <span className="type-eyebrow text-muted-foreground">{eyebrow}</span>
        )}
        <Heading
          id={titleId}
          ref={titleRef}
          tabIndex={titleRef ? -1 : undefined}
          className="type-section outline-none"
        >
          {title}
        </Heading>
      </div>
      {aside && <div className="shrink-0 text-sm font-medium">{aside}</div>}
    </div>
  );
}

function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-header"
      className={cn("flex flex-col gap-1 px-card pt-card", className)}
      {...props}
    />
  );
}

function CardTitle({
  className,
  level = 2,
  ...props
}: React.ComponentProps<"h2"> & { level?: 2 | 3 }) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <Heading
      data-slot="card-title"
      className={cn("type-section", className)}
      {...props}
    />
  );
}

function CardDescription({ className, ...props }: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="card-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  );
}

function CardContent({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-content"
      className={cn("flex flex-col gap-stack p-card", className)}
      {...props}
    />
  );
}

function CardFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-footer"
      className={cn(
        "flex flex-wrap items-center gap-2 border-t border-border px-card py-stack",
        className,
      )}
      {...props}
    />
  );
}

export {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHead,
  CardHeader,
  CardTitle,
};
