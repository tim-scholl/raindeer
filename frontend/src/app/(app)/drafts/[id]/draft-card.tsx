import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode, type Ref } from "react";

import { Card, CardContent, CardHead } from "@/components/ui/card";

/**
 * A card of the draft's page: a region named by its head's title. With `titleRef` the title can
 * take focus, for a control in the card that leaves the page when used.
 */
export function DraftCard({
  icon,
  title,
  titleRef,
  aside,
  children,
}: {
  icon: LucideIcon;
  title: string;
  titleRef?: Ref<HTMLHeadingElement>;
  aside?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card role="region" aria-labelledby={id}>
      <CardHead
        icon={icon}
        title={title}
        titleId={id}
        titleRef={titleRef}
        aside={aside}
        className="items-center"
      />
      <CardContent>{children}</CardContent>
    </Card>
  );
}
