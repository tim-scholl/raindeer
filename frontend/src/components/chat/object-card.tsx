"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import type { OnRun } from "@/components/objects/action-buttons";
import { FindingCard } from "@/components/objects/finding-card";
import { OBJECT_ICON } from "@/components/provenance/object-icon";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { Card } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

import { ObjectName } from "./object-name";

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
      <h3 className="type-eyebrow text-muted-foreground">{t("objects")}</h3>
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
 * stays the user's click. Once the user accepts or dismisses it here, the card says what that
 * did (task A.3); one that Now no longer lists otherwise (resolved elsewhere, or after a reload)
 * is a plain card, since no view gives a finding's status.
 */
function FindingObject({ finding }: { finding: S["ObjectRef"] }) {
  const now = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  const item = now.data?.findings.find((f) => f.id === finding.id);
  const [outcome, setOutcome] = useState<Outcome>();

  const onRun: OnRun = (action, result) => {
    if (!item || (action !== "accept_finding" && action !== "dismiss_finding"))
      return;
    // An answer names a finding only as an agent's proposal (the command tools' results).
    const command =
      item.payload.kind === "agent_proposal" ? item.payload.command : "";
    // Settles after the command's refetch, which has dropped the finding from Now; a refusal
    // keeps the card, its message under the button.
    result.then(
      () => setOutcome({ dismissed: action === "dismiss_finding", command }),
      () => undefined,
    );
  };

  if (outcome) return <ProposalOutcome outcome={outcome} finding={finding} />;
  return item ? (
    <FindingCard finding={item} onRun={onRun} />
  ) : (
    <ObjectCard object={finding} />
  );
}

type Outcome = { dismissed: boolean; command: string };

/** What the user's click on a proposal did, focused in place of its buttons. */
function ProposalOutcome({
  outcome,
  finding,
}: {
  outcome: Outcome;
  finding: S["ObjectRef"];
}) {
  const t = useTranslations("chat");
  const tProvenance = useTranslations("provenance");
  const said = useRef<HTMLParagraphElement>(null);
  useEffect(() => said.current?.focus(), []);
  return (
    <Card className="motion-enter flex-row items-center justify-between gap-3 rounded-xl px-3 py-2">
      <p
        ref={said}
        role="status"
        tabIndex={-1}
        className="flex items-center gap-2 font-medium"
      >
        <IconTile icon={CircleCheck} tone="success" size="sm" />
        {outcome.dismissed
          ? t("proposal.dismissed")
          : t("proposal.accepted", { command: outcome.command })}
      </p>
      <ProvenanceDrawer of={finding}>
        <button
          type="button"
          className="min-h-11 shrink-0 text-sm text-primary hover:underline"
        >
          {t("origin")}
          <span className="sr-only">
            : {tProvenance(`objectType.${finding.type}`)}
          </span>
        </button>
      </ProvenanceDrawer>
    </Card>
  );
}

function ObjectCard({ object }: { object: S["ObjectRef"] }) {
  const t = useTranslations("chat");
  const to = href[object.type]?.(object.id);
  const name = <ObjectName object={object} />;
  return (
    <Card className="flex-row items-center gap-3 rounded-xl px-3 py-2">
      <IconTile icon={OBJECT_ICON[object.type]} tone="neutral" size="sm" />
      {to ? (
        <Link
          href={to}
          className="min-w-0 grow font-medium first-letter:uppercase"
        >
          {name}
        </Link>
      ) : (
        <span className="min-w-0 grow font-medium first-letter:uppercase">
          {name}
        </span>
      )}
      <ProvenanceDrawer of={object}>
        <button
          type="button"
          className="min-h-11 shrink-0 text-sm text-primary hover:underline"
        >
          {t("origin")}
          <span className="sr-only">: {name}</span>
        </button>
      </ProvenanceDrawer>
    </Card>
  );
}
