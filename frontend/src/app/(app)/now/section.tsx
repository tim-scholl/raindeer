import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode, type Ref } from "react";

import { Card, CardHead } from "@/components/ui/card";

/**
 * A titled card of Now: the card's head (its icon, the title, an optional link beside it, "All
 * benefits") over the section's rows. With `ref` the section can take the focus from a script
 * (a row that had it leaving), announced by its name.
 */
export function Section({
  title,
  icon,
  aside,
  ref,
  children,
}: {
  title: string;
  icon: LucideIcon;
  aside?: ReactNode;
  ref?: Ref<HTMLElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      ref={ref}
      aria-labelledby={id}
      tabIndex={ref ? -1 : undefined}
      className="rounded-2xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
    >
      <Card className="pb-2">
        <CardHead
          icon={icon}
          title={title}
          titleId={id}
          aside={aside}
          className="items-center pb-3"
        />
        <div className="px-card">{children}</div>
      </Card>
    </section>
  );
}
