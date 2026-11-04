import { useId, type ReactNode } from "react";

import { cn } from "@/lib/utils";

const card = "rounded-[14px] border border-border bg-card";

/** A titled card of the decision and draft pages. */
export function Section({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn(card, "flex flex-col gap-3 px-6 pt-5 pb-3")}
    >
      <h2 id={id} className="font-heading text-xl font-medium">
        {title}
      </h2>
      {children}
    </section>
  );
}
