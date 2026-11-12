import { FileText } from "lucide-react";
import Link from "next/link";

import { SharedElement } from "@/components/shell/page-transition";

export default function Page() {
  return (
    <div className="flex flex-col gap-4">
      <Link
        href="/styleguide/transition/a"
        className="w-fit text-primary underline"
      >
        All documents
      </Link>
      <div className="flex items-center gap-4">
        <SharedElement name="document-1-icon">
          <span className="flex size-16 shrink-0 items-center justify-center rounded-2xl bg-brand-subtle text-brand-subtle-foreground">
            <FileText aria-hidden className="size-8" />
          </span>
        </SharedElement>
        <div className="flex flex-col gap-1">
          <span className="type-eyebrow text-muted-foreground">Kela</span>
          <h1 className="type-title">Housing allowance decision</h1>
        </div>
      </div>
      <p className="max-w-prose text-muted-foreground">
        Received 3.11.2026. TEST content: the decision&apos;s explanation, its
        values and what follows from it would stand here.
      </p>
    </div>
  );
}
