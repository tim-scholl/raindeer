import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

export type IconTileTone =
  "brand" | "neutral" | "success" | "info" | "warning" | "danger";

const tones: Record<IconTileTone, string> = {
  // On a highlighted card the ground is the brand-subtle one already: the tile takes the card's.
  brand:
    "bg-brand-subtle text-brand-subtle-foreground in-data-highlighted:bg-card",
  neutral: "bg-secondary text-secondary-foreground",
  success: "bg-success text-success-foreground",
  info: "bg-info text-info-foreground",
  warning: "bg-warning text-warning-foreground",
  danger: "bg-danger text-danger-foreground",
};

const sizes = {
  sm: "size-8 rounded-lg [&_svg]:size-4",
  md: "size-10 rounded-xl [&_svg]:size-5",
  lg: "size-12 rounded-2xl [&_svg]:size-6",
};

/** An icon on a tinted rounded square: the head of a card, a row or a tile. Decoration. */
function IconTile({
  icon: Icon,
  tone = "brand",
  size = "md",
  className,
}: {
  icon: LucideIcon;
  tone?: IconTileTone;
  size?: keyof typeof sizes;
  className?: string;
}) {
  return (
    <span
      data-slot="icon-tile"
      aria-hidden
      className={cn(
        "flex shrink-0 items-center justify-center",
        tones[tone],
        sizes[size],
        className,
      )}
    >
      <Icon strokeWidth={1.7} />
    </span>
  );
}

export { IconTile };
