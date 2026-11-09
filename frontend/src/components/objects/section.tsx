import { useId, type ReactNode, type Ref } from "react";

import { cn } from "@/lib/utils";

const card = "rounded-[14px] border border-border bg-card";

/**
 * A titled card of the decision and draft pages. With `headingRef` the heading can take focus,
 * for a control in the card that leaves the page when used.
 */
export function Section({
  title,
  headingRef,
  children,
}: {
  title: string;
  headingRef?: Ref<HTMLHeadingElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn(card, "flex flex-col gap-3 px-6 pt-5 pb-3")}
    >
      <h2
        id={id}
        ref={headingRef}
        tabIndex={headingRef ? -1 : undefined}
        className="font-heading text-xl font-medium outline-none"
      >
        {title}
      </h2>
      {children}
    </section>
  );
}
