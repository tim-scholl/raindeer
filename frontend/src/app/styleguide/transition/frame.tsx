import Link from "next/link";
import type { ReactNode } from "react";

/** The frame that stays while the two pages change. */
export function TransitionFrame({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6 px-gutter py-page sm:px-page">
      <header>
        <Link
          href="/styleguide#motion"
          className="text-sm text-primary underline"
        >
          Back to the component page
        </Link>
      </header>
      {children}
    </div>
  );
}
