import type { ReactNode } from "react";

type Look = { theme: "light" | "dark"; name: string };

const LIGHT: Look = { theme: "light", name: "Light" };
const DARK: Look = { theme: "dark", name: "Dark" };

/** A region in one theme, whatever the page's own theme. */
function Panel({ look, children }: { look: Look; children: ReactNode }) {
  return (
    <section
      aria-label={look.name}
      data-theme={look.theme}
      className="flex min-w-0 flex-col gap-4 rounded-2xl border border-border bg-background p-5 text-foreground sm:p-6"
    >
      <p className="type-eyebrow text-muted-foreground">{look.name}</p>
      {children}
    </section>
  );
}

/** The same content in the light and the dark theme, side by side. */
export function Both({ children }: { children: ReactNode }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel look={LIGHT}>{children}</Panel>
      <Panel look={DARK}>{children}</Panel>
    </div>
  );
}

export function Section({
  id,
  title,
  note,
  children,
}: {
  id: string;
  title: string;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex scroll-mt-28 flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id={id} className="type-title">
          {title}
        </h2>
        {note && (
          <p className="max-w-prose text-sm text-muted-foreground">{note}</p>
        )}
      </div>
      {children}
    </section>
  );
}

/** One variant of a comparison, with its name above it. */
export function Variant({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}
