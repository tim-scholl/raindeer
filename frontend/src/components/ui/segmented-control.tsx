"use client";

import type { LucideIcon } from "lucide-react";
import { RadioGroup } from "radix-ui";

import { cn } from "@/lib/utils";

export type Segment<T extends string> = {
  value: T;
  label: string;
  icon?: LucideIcon;
  /** The label's language, where it differs from the page's (a language's own name). */
  lang?: string;
};

/**
 * One of a few options side by side (a view, the theme). A radio group: Tab reaches the chosen
 * segment, the arrow keys move the choice.
 */
function SegmentedControl<T extends string>({
  label,
  value,
  onValueChange,
  options,
  className,
}: {
  label: string;
  value: T;
  onValueChange: (value: T) => void;
  options: Segment<T>[];
  className?: string;
}) {
  return (
    <RadioGroup.Root
      data-slot="segmented-control"
      aria-label={label}
      orientation="horizontal"
      value={value}
      onValueChange={(next) => onValueChange(next as T)}
      className={cn(
        "inline-flex w-fit gap-1 rounded-lg border border-border bg-muted p-1",
        className,
      )}
    >
      {options.map(({ value: option, label: text, icon: Icon, lang }) => (
        <RadioGroup.Item
          key={option}
          value={option}
          lang={lang}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-muted-foreground transition-[color,background-color,box-shadow] duration-(--motion-fast) ease-standard outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 data-[state=checked]:bg-card data-[state=checked]:text-foreground data-[state=checked]:shadow-xs"
        >
          {Icon && <Icon aria-hidden className="size-4" />}
          {text}
        </RadioGroup.Item>
      ))}
    </RadioGroup.Root>
  );
}

export { SegmentedControl };
