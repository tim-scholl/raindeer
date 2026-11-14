import type { ReactNode, Ref } from "react";

/** The page's h1; `ref` lets a screen that replaces its content move focus to it. */
export function PageTitle({
  children,
  ref,
}: {
  children: ReactNode;
  ref?: Ref<HTMLHeadingElement>;
}) {
  return (
    <h1
      ref={ref}
      tabIndex={ref ? -1 : undefined}
      className="type-title outline-none"
    >
      {children}
    </h1>
  );
}
