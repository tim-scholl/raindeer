import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

export type StepCircleState = "done" | "next" | "later";

const states: Record<StepCircleState, string> = {
  done: "bg-primary text-primary-foreground",
  next: "border-2 border-brand bg-brand-subtle text-brand-subtle-foreground",
  later: "border border-border text-muted-foreground",
};

/**
 * A step's number in a circle; a done step shows a check. Decoration: the step's state is said in
 * words beside it (a status chip), never by the circle alone. `moment` marks a step that has just
 * been completed: its check pops in with a brand ring, once (ADR-0032's brand moment).
 */
function StepCircle({
  number,
  state,
  moment = false,
  className,
}: {
  number: number;
  state: StepCircleState;
  moment?: boolean;
  className?: string;
}) {
  return (
    <span
      data-slot="step-circle"
      data-state={state}
      data-moment={moment || undefined}
      aria-hidden
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
        states[state],
        moment && "motion-pop",
        className,
      )}
    >
      {state === "done" ? (
        <Check className="size-4" strokeWidth={2.4} />
      ) : (
        number
      )}
    </span>
  );
}

export { StepCircle };
