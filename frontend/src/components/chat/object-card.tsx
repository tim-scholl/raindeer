"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { FindingCard } from "@/components/objects/finding-card";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

type S = components["schemas"];

// The page that shows each object; the others have none.
const href: Partial<Record<S["ObjectType"], (id: string) => string>> = {
  decision: (id) => `/decisions/${id}`,
  document: (id) => `/documents/${id}`,
  draft: (id) => `/drafts/${id}`,
  deadline: () => "/timeline",
  obligation: () => "/timeline",
  fact: () => "/your-file",
  benefit: () => "/benefits",
  scenario: () => "/what-if",
  finding: () => "/now",
};

/** The objects an answer names, each as a card; the stream gives references only. */
export function ObjectCards({ objects }: { objects: S["ObjectRef"][] }) {
  const t = useTranslations("chat");
  if (objects.length === 0) return null;
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold text-muted-foreground">
        {t("objects")}
      </h3>
      <ul className="flex flex-col gap-2">
        {objects.map((object) => (
          <li key={`${object.type}-${object.id}`}>
            {object.type === "finding" ? (
              <FindingObject finding={object} />
            ) : (
              <ObjectCard object={object} />
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * A finding, e.g. an agent's proposal (ADR-0008), from `/v1/now` with its own actions: accepting
 * stays the user's click. One that Now no longer lists (resolved) is a plain card.
 */
function FindingObject({ finding }: { finding: S["ObjectRef"] }) {
  const now = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  const item = now.data?.findings.find((f) => f.id === finding.id);
  return item ? (
    <FindingCard finding={item} />
  ) : (
    <ObjectCard object={finding} />
  );
}

function ObjectCard({ object }: { object: S["ObjectRef"] }) {
  const t = useTranslations("chat");
  const tProvenance = useTranslations("provenance");
  const label = tProvenance(`objectType.${object.type}`);
  const to = href[object.type]?.(object.id);
  return (
    <div className="flex items-center justify-between gap-3 rounded-[10px] border border-border bg-card px-3.5 py-2">
      {to ? (
        <Link href={to} className="font-medium">
          {label}
        </Link>
      ) : (
        <span className="font-medium">{label}</span>
      )}
      <ProvenanceDrawer of={object}>
        <button
          type="button"
          className="min-h-11 text-sm text-primary hover:underline"
        >
          {t("origin")}
          <span className="sr-only">: {label}</span>
        </button>
      </ProvenanceDrawer>
    </div>
  );
}
