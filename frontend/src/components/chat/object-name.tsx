"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";

import { DocumentName } from "@/app/(app)/documents/document-status";
import { useLabel } from "@/app/(app)/your-file/values";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

type S = components["schemas"];
type Ref = S["ObjectRef"];

/**
 * An object's name, read from the view its own page uses (same query key, so the cache is
 * shared): a fact's label, a deadline's kind, a decision's title. The stream names objects by
 * type and id only (ADR-0023), so until the view answers, or for a type without one, the type.
 */
export function ObjectName({ object }: { object: Ref }) {
  switch (object.type) {
    case "fact":
      return <FactName object={object} />;
    case "deadline":
    case "obligation":
      return <TimelineName object={object} />;
    case "decision":
      return <DecisionName object={object} />;
    case "document":
      return <DocumentObjectName object={object} />;
    case "draft":
      return <DraftName object={object} />;
    case "benefit":
      return <BenefitName object={object} />;
    default:
      return <TypeName object={object} />;
  }
}

function TypeName({ object }: { object: Ref }) {
  const t = useTranslations("provenance");
  return t(`objectType.${object.type}`);
}

function FactName({ object }: { object: Ref }) {
  const label = useLabel();
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
  });
  const fact = file.data?.facts.find((f) => f.id === object.id);
  return fact ? label(fact.key) : <TypeName object={object} />;
}

function TimelineName({ object }: { object: Ref }) {
  const t = useTranslations("objects");
  const timeline = useQuery({
    queryKey: ["timeline"],
    queryFn: () => unwrap(api.GET("/v1/timeline")),
  });
  const entry = timeline.data?.entries.find((e) => e.id === object.id);
  if (entry?.kind === "deadline")
    return t(`deadlineKind.${entry.deadline_kind}`);
  if (entry?.kind === "obligation")
    return t(`obligationKind.${entry.obligation_kind}`);
  return <TypeName object={object} />;
}

function DecisionName({ object }: { object: Ref }) {
  const t = useTranslations("decision");
  const tObjects = useTranslations("objects");
  const query = useQuery({
    queryKey: ["decisions", object.id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/decisions/{decision_id}", {
          params: { path: { decision_id: object.id } },
        }),
      ),
  });
  const decision = query.data;
  if (!decision) return <TypeName object={object} />;
  // As the decision page titles it.
  return decision.benefit
    ? t("title", { benefit: tObjects(`benefit.${decision.benefit}`) })
    : t("unknownBenefit");
}

function DocumentObjectName({ object }: { object: Ref }) {
  const query = useQuery({
    queryKey: ["documents"],
    queryFn: () => unwrap(api.GET("/v1/documents")),
  });
  const document = query.data?.documents.find((d) => d.id === object.id);
  return document ? (
    <DocumentName document={document} />
  ) : (
    <TypeName object={object} />
  );
}

function DraftName({ object }: { object: Ref }) {
  const t = useTranslations("objects");
  const query = useQuery({
    queryKey: ["drafts"],
    queryFn: () => unwrap(api.GET("/v1/drafts")),
  });
  const draft = query.data?.drafts.find((d) => d.id === object.id);
  return draft ? t(`draftType.${draft.type}`) : <TypeName object={object} />;
}

function BenefitName({ object }: { object: Ref }) {
  const t = useTranslations("objects");
  const query = useQuery({
    queryKey: ["benefits"],
    queryFn: () => unwrap(api.GET("/v1/benefits")),
  });
  const benefit = query.data?.benefits.find((b) => b.id === object.id);
  return benefit ? (
    t(`benefit.${benefit.benefit_code}`)
  ) : (
    <TypeName object={object} />
  );
}
