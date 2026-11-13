import { useTranslations } from "next-intl";

import { StepCircle, type StepCircleState } from "@/components/ui/step-circle";
import { cn } from "@/lib/utils";

const steps = ["preferences", "questions", "documents"] as const;

/**
 * Where a new user is in the setup (task 10.12a): the deal screen's preferences, the questions,
 * then what to bring. The current step is `aria-current`; a done step says so in words.
 */
export function SetupSteps({ current }: { current: 1 | 2 | 3 }) {
  const t = useTranslations("onboarding.setup");
  return (
    <ol aria-label={t("label")} className="flex items-center gap-2">
      {steps.map((key, index) => {
        const state: StepCircleState =
          index + 1 < current
            ? "done"
            : index + 1 === current
              ? "next"
              : "later";
        return (
          <li
            key={key}
            aria-current={state === "next" ? "step" : undefined}
            className={cn(
              "flex items-center gap-2",
              index > 0 ? "flex-1" : "shrink-0",
            )}
          >
            {/* The line from the step before: in the brand colour up to the current step. */}
            {index > 0 && (
              <span
                aria-hidden
                className={cn(
                  "h-px min-w-3 flex-1",
                  state === "later" ? "bg-border" : "bg-primary",
                )}
              />
            )}
            <StepCircle number={index + 1} state={state} />
            {/* Below 640 px only the current step's name is shown; all are read. */}
            <span
              data-slot="step-label"
              className={cn(
                "type-small whitespace-nowrap",
                state === "next"
                  ? "font-medium"
                  : "text-muted-foreground max-sm:sr-only",
              )}
            >
              {t(key)}
              {state === "done" && (
                <span className="sr-only"> ({t("done")})</span>
              )}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
