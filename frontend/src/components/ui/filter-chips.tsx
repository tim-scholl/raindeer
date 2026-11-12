"use client";

import { RadioGroup } from "radix-ui";

import { cn } from "@/lib/utils";

export type FilterChip<T extends string> = {
  value: T;
  label: string;
  count: number;
};

/**
 * One filter of a few, each with how many it shows ("Income 3"). A radio group like
 * `SegmentedControl`, but the chips wrap onto more lines on a narrow screen: Tab reaches the
 * chosen chip, the arrow keys move the choice.
 */
function FilterChips<T extends string>({
  label,
  value,
  onValueChange,
  options,
  className,
}: {
  label: string;
  value: T;
  onValueChange: (value: T) => void;
  options: FilterChip<T>[];
  className?: string;
}) {
  return (
    <RadioGroup.Root
      data-slot="filter-chips"
      aria-label={label}
      orientation="horizontal"
      value={value}
      onValueChange={(next) => onValueChange(next as T)}
      className={cn("flex flex-wrap gap-2", className)}
    >
      {options.map(({ value: option, label: text, count }) => (
        <RadioGroup.Item
          key={option}
          value={option}
          className="group inline-flex min-h-9 items-center gap-2 rounded-full border border-border bg-card py-1 pr-1.5 pl-3.5 text-sm font-medium text-muted-foreground transition-[color,background-color,border-color] duration-(--motion-fast) ease-standard outline-none hover:border-brand hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 data-[state=checked]:border-brand data-[state=checked]:bg-brand-subtle data-[state=checked]:text-brand-subtle-foreground"
        >
          {/* The space keeps the name "Income 3", not "Income3"; the gap lays it out. */}
          {text}{" "}
          <span className="min-w-6 rounded-full bg-muted px-1.5 py-0.5 text-center text-xs tabular-nums group-data-[state=checked]:bg-card">
            {count}
          </span>
        </RadioGroup.Item>
      ))}
    </RadioGroup.Root>
  );
}

export { FilterChips };
