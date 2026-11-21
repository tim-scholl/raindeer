"use client";

import { Slider as SliderPrimitive } from "radix-ui";

import { cn } from "@/lib/utils";

/**
 * One value on a range (an amount to try): a focusable thumb the arrow keys move by `step`, Home
 * and End to the ends, PageUp and PageDown by ten steps. `label` names it; `valueText` is what a
 * screen reader reads instead of the bare number ("€3,000.00 a month"). The range and the step
 * are bounds of the control, not values shown as facts.
 */
function Slider({
  value,
  onValueChange,
  min,
  max,
  step,
  label,
  valueText,
  className,
  ...props
}: Omit<
  SliderPrimitive.SliderProps,
  "value" | "onValueChange" | "min" | "max" | "step" | "aria-label"
> & {
  value: number;
  onValueChange: (value: number) => void;
  min: number;
  max: number;
  step: number;
  label: string;
  valueText?: string;
}) {
  return (
    <SliderPrimitive.Root
      data-slot="slider"
      value={[value]}
      onValueChange={([next]) => onValueChange(next)}
      min={min}
      max={max}
      step={step}
      className={cn(
        "relative flex min-h-11 w-full touch-none items-center select-none data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <SliderPrimitive.Track
        data-slot="slider-track"
        className="relative h-2 w-full grow overflow-hidden rounded-full bg-muted ring-1 ring-border ring-inset"
      >
        <SliderPrimitive.Range
          data-slot="slider-range"
          className="absolute h-full bg-primary"
        />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb
        data-slot="slider-thumb"
        aria-label={label}
        aria-valuetext={valueText}
        className="block size-6 rounded-full border-2 border-primary bg-card shadow-xs transition-[box-shadow] duration-(--motion-fast) ease-standard outline-none focus-visible:ring-4 focus-visible:ring-ring/50"
      />
    </SliderPrimitive.Root>
  );
}

export { Slider };
