import type { ReactNode } from "react";

import { PageTransition } from "@/components/shell/page-transition";

// Between the app's pages the content cross-fades (ADR-0032). A template, not the layout: it
// mounts anew on every navigation, so the new page enters and the old one leaves while the shell
// stays.
export default function AppTemplate({ children }: { children: ReactNode }) {
  return <PageTransition>{children}</PageTransition>;
}
