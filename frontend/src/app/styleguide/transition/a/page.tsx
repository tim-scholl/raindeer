import { FileText } from "lucide-react";
import Link from "next/link";

import { SharedElement } from "@/components/shell/page-transition";
import { Card } from "@/components/ui/card";

// TEST documents, as Documents lists them.
const documents = [
  {
    id: "1",
    name: "Kela decision, housing allowance",
    meta: "Received 3.11.2026",
  },
  { id: "2", name: "Payslip, October", meta: "Received 31.10.2026" },
  { id: "3", name: "Rent increase notice", meta: "Received 24.10.2026" },
];

export default function Page() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="type-title">Documents</h1>
      <p className="text-muted-foreground">
        Open the first document: its card becomes the page&apos;s header.
      </p>
      <ul className="flex flex-col gap-3">
        {documents.map((document) => (
          <li key={document.id}>
            <Card interactive>
              <Link
                href="/styleguide/transition/b"
                className="flex items-center gap-3 p-card outline-none"
              >
                {document.id === "1" ? (
                  <SharedElement name="document-1-icon">
                    <DocumentIcon />
                  </SharedElement>
                ) : (
                  <DocumentIcon />
                )}
                <span className="flex flex-col">
                  <span className="type-item">{document.name}</span>
                  <span className="text-sm text-muted-foreground">
                    {document.meta}
                  </span>
                </span>
              </Link>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}

function DocumentIcon() {
  return (
    <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-subtle text-brand-subtle-foreground">
      <FileText aria-hidden className="size-5" />
    </span>
  );
}
