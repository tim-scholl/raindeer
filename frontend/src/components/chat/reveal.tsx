"use client";

import { ChevronDown } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * A button that opens its content in place, as the trace's does: a long calculation stays out of
 * the narrow panel until the person asks for it.
 */
export function Reveal({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        onClick={() => setOpen(!open)}
        className={cn(
          buttonVariants({ variant: "outline" }),
          "w-fit py-2 text-left whitespace-normal",
        )}
      >
        {label}
        <ChevronDown
          aria-hidden
          className={cn(
            "transition-transform duration-(--motion-base)",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div id={panel} className="motion-reveal min-w-0">
          {children}
        </div>
      )}
    </div>
  );
}
