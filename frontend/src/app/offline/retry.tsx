"use client";

import { Button } from "@/components/ui/button";

/** The worker serves the offline page at the URL that failed; this loads that URL again. */
export function Retry({ children }: { children: string }) {
  return (
    <Button className="w-fit" onClick={() => location.reload()}>
      {children}
    </Button>
  );
}
