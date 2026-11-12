import type { ReactNode } from "react";

import { PageTransition } from "@/components/shell/page-transition";

// A template mounts anew on every navigation, so its content enters and the old one leaves.
export default function Template({ children }: { children: ReactNode }) {
  return <PageTransition>{children}</PageTransition>;
}
