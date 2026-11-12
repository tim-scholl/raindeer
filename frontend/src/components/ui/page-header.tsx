import type { ReactNode, Ref } from "react";

import { PageTitle } from "@/components/shell/page-title";
import { cn } from "@/lib/utils";

/**
 * The top of a page: its one h1, a line on what it's for, and the page's own actions. `eyebrow` is
 * a short tracked line above the title (today's date, the authority). The page's own gap spaces it from
 * what follows.
 */
function PageHeader({
  title,
  eyebrow,
  description,
  actions,
  titleRef,
  className,
}: {
  title: ReactNode;
  eyebrow?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  titleRef?: Ref<HTMLHeadingElement>;
  className?: string;
}) {
  return (
    <header
      data-slot="page-header"
      className={cn(
        "flex flex-wrap items-end justify-between gap-x-6 gap-y-3",
        className,
      )}
    >
      <div className="flex max-w-prose flex-col gap-1.5">
        {eyebrow && (
          <span className="type-eyebrow text-muted-foreground">{eyebrow}</span>
        )}
        <PageTitle ref={titleRef}>{title}</PageTitle>
        {description && <p className="text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export { PageHeader };
