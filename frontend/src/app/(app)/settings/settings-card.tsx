import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode } from "react";

import { Card, CardContent, CardHead } from "@/components/ui/card";

/** A card of Settings: a region named by its head's title. */
export function SettingsCard({
  icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card role="region" aria-labelledby={id}>
      <CardHead
        icon={icon}
        title={title}
        titleId={id}
        className="items-center"
      />
      <CardContent>{children}</CardContent>
    </Card>
  );
}
