"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState } from "react";

import type { Question } from "@/app/(app)/onboarding/questions";
import { ActionButtons } from "@/components/objects/action-buttons";
import { Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

import { CorrectFact } from "./correct-fact";
import { useFactText, useLabel } from "./values";

type S = components["schemas"];

const categories: S["FactCategory"][] = [
  "household",
  "housing",
  "income",
  "situation",
  "benefits",
  "expenses",
];

const card =
  "flex min-w-0 flex-col gap-2 rounded-[10px] border border-border bg-card px-4 py-3";

/**
 * The question a fact's correction asks: the catalog's for its key, else one of the fact's own
 * type. None for a period or for a code outside the catalog, which have no input yet.
 */
function questionFor(
  fact: S["FactItem"],
  catalog: S["OnboardingCatalog"],
): Question | undefined {
  const asked = catalog.sections
    .flatMap((section) => section.questions)
    .find((question) => question.fact_key === fact.key);
  if (asked) return asked;
  // shortcut: documents map only money and code keys, and their code key is in the catalog;
  // a document key of another type needs its input in `AnswerInput`.
  if (fact.value.type === "period" || fact.value.type === "code") return;
  return {
    id: fact.key,
    fact_key: fact.key,
    required: true,
    show_if: null,
    value_type: fact.value.type,
    unit: fact.unit,
    codes: null,
  };
}

/** `GET /v1/file` by category: every value with its origin, to confirm, correct or dismiss. */
export function YourFile() {
  const t = useTranslations("file");
  const tNav = useTranslations("shell.nav");
  const tErrors = useTranslations("errors");
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
  });
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  // The fact a correction just made, whose row takes the focus.
  const [corrected, setCorrected] = useState<string>();

  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <PageHeader title={tNav("yourFile")} description={t("intro")} />
      {file.data && catalog.data ? (
        file.data.facts.length === 0 ? (
          <p>{t("empty")}</p>
        ) : (
          categories.map((category) => {
            const facts = file.data.facts.filter(
              (fact) => fact.category === category,
            );
            return (
              facts.length > 0 && (
                <Category key={category} title={t(`category.${category}`)}>
                  {facts.map((fact) => (
                    <FactRow
                      key={fact.id}
                      fact={fact}
                      question={questionFor(fact, catalog.data.onboarding)}
                      focus={fact.id === corrected}
                      onCorrected={setCorrected}
                    />
                  ))}
                </Category>
              )
            );
          })
        )
      ) : file.isError || catalog.isError ? (
        <p role="alert">{tErrors(errorKey(file.error ?? catalog.error))}</p>
      ) : (
        <PageSkeleton label={t("loading")} />
      )}
    </div>
  );
}

function Category({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="font-heading text-xl font-medium">
        {title}
      </h2>
      <ul className="flex flex-col gap-3">{children}</ul>
    </section>
  );
}

function FactRow({
  fact,
  question,
  focus,
  onCorrected,
}: {
  fact: S["FactItem"];
  question: Question | undefined;
  focus: boolean;
  onCorrected: (id: string) => void;
}) {
  const t = useTranslations("file");
  const label = useLabel()(fact.key);
  const text = useFactText();
  const id = useId();
  const [correcting, setCorrecting] = useState(false);
  // After a cancel, or on the row a correction made, focus goes to the "Correct" button.
  const [cancelled, setCancelled] = useState(false);
  const correct = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (cancelled || focus) correct.current?.focus();
  }, [cancelled, focus]);
  const correctable = question && fact.actions.includes("correct_fact");

  return (
    <li aria-labelledby={id} className={card}>
      <span id={id} className="text-sm text-muted-foreground">
        {label}
      </span>
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-medium">
          {text(question, fact.value, fact.unit)}
        </span>
        <ProvenanceBadge
          kind={fact.provenance}
          of={{ type: "fact", id: fact.id }}
          value={(value) => text(question, value, fact.unit)}
        />
      </span>
      {fact.valid_from && (
        <span className="text-sm text-muted-foreground">
          <Period value={{ start: fact.valid_from, end: fact.valid_to }} />
        </span>
      )}
      {fact.status === "proposed" && <p className="text-sm">{t("proposed")}</p>}
      {correcting && question ? (
        <CorrectFact
          fact={fact}
          question={question}
          label={label}
          onCancel={() => {
            setCorrecting(false);
            setCancelled(true);
          }}
          onCorrected={onCorrected}
        />
      ) : (
        <div className="flex flex-wrap items-start gap-2">
          {correctable && (
            <Button
              ref={correct}
              variant="outline"
              className="mt-1.5"
              onClick={() => {
                setCancelled(false);
                setCorrecting(true);
              }}
            >
              {t("correct")}
            </Button>
          )}
          <ActionButtons
            actions={fact.actions}
            on={{ type: "fact", id: fact.id }}
          />
        </div>
      )}
    </li>
  );
}
