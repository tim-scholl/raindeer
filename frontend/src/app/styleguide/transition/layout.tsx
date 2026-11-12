import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { TransitionFrame } from "./frame";

export const metadata: Metadata = {
  title: "Page transition · rAIndeer",
  robots: { index: false },
};

/**
 * Two pages to navigate between (ADR-0032): the page transition and a shared element, as the
 * component page's reference and the reduced-motion check's target. Development only.
 */
export default function Layout({
  children,
}: LayoutProps<"/styleguide/transition">) {
  if (process.env.NODE_ENV === "production") notFound();
  return <TransitionFrame>{children}</TransitionFrame>;
}
