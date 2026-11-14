import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode, type Ref } from "react";

import { Card, CardHead } from "@/components/ui/card";

/**
 * A titled card of the decision page, with its head (ADR-0032). With `headingRef` the heading can
 * take focus, for a control in the card that leaves the page when used.
 */
export function Section({
  title,
  icon,
  headingRef,
  children,
}: {
  title: string;
  icon: LucideIcon;
  headingRef?: Ref<HTMLHeadingElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <Card className="gap-3 pb-card">
        <CardHead
          icon={icon}
          title={title}
          titleId={id}
          titleRef={headingRef}
          className="items-center"
        />
        <div className="flex flex-col gap-3 px-card">{children}</div>
      </Card>
    </section>
  );
}
