import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { Styleguide } from "./styleguide";

export const metadata: Metadata = {
  title: "Components · rAIndeer",
  robots: { index: false },
};

/**
 * The component page (ADR-0031): every token and shared component in both themes, the reference
 * for phase 10's screens. Development only: a production build answers 404. Not user-facing, so
 * its own labels are English; the components it shows use the app's messages.
 */
export default function Page() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Styleguide />;
}
