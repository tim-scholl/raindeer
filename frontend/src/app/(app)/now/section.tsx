import { useId, type ReactNode } from "react";

/** A titled card of Now, with an optional link beside the title ("All benefits"). */
export function Section({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="rounded-xl border border-border bg-card px-card pt-5 pb-2 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 pb-3 text-sm font-medium">
        <h2 id={id} className="font-heading text-xl font-medium tracking-tight">
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
