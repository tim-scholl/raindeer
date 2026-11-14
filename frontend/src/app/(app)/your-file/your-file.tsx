"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BriefcaseBusiness,
  ClipboardCheck,
  FolderOpen,
  HandCoins,
  House,
  Layers,
  Receipt,
  UsersRound,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef, useState } from "react";

import type { Question } from "@/app/(app)/onboarding/questions";
import { OriginIcon, origin, underline } from "@/components/provenance/origin";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { LeavingList } from "@/components/ui/leaving-list";
import { PageHeader } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { FactRow } from "./fact-row";
import { SeriesRow } from "./fact-series";
import { fileRows, fileSummary, type FileSummary } from "./file-rows";
import { useLabel } from "./values";

type S = components["schemas"];

const categories: { category: S["FactCategory"]; icon: LucideIcon }[] = [
  { category: "household", icon: UsersRound },
  { category: "housing", icon: House },
  { category: "income", icon: Wallet },
  { category: "situation", icon: BriefcaseBusiness },
  { category: "benefits", icon: HandCoins },
  { category: "expenses", icon: Receipt },
];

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

/**
 * `GET /v1/file`: what the file holds at a glance, then a card per category with every value and
 * its origin, to confirm, correct or dismiss.
 */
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
    <div className="motion-stagger flex flex-col gap-6">
      <PageHeader band title={tNav("yourFile")} description={t("intro")} />
      {file.data && catalog.data ? (
        file.data.facts.length === 0 ? (
          <EmptyState
            icon={FolderOpen}
            title={t("empty.title")}
            description={t("empty.description")}
          />
        ) : (
          <>
            <Summary summary={fileSummary(file.data.facts)} />
            {/* Two columns from 1024 px, where the side bar is full width (task 10.6). */}
            <div className="grid items-start gap-5 lg:grid-cols-2">
              {categories.map(({ category, icon }) => {
                const facts = file.data.facts.filter(
                  (fact) => fact.category === category,
                );
                return (
                  facts.length > 0 && (
                    <CategoryCard
                      key={category}
                      title={t(`category.${category}`)}
                      icon={icon}
                      facts={facts}
                      catalog={catalog.data.onboarding}
                      corrected={corrected}
                      onCorrected={setCorrected}
                      onFocused={() => setCorrected(undefined)}
                    />
                  )
                );
              })}
            </div>
          </>
        )
      ) : file.isError || catalog.isError ? (
        <p role="alert">{tErrors(errorKey(file.error ?? catalog.error))}</p>
      ) : (
        <PageSkeleton label={t("loading")} />
      )}
    </div>
  );
}

/** How many values the file holds and where they come from, and how many wait for the user. */
function Summary({ summary }: { summary: FileSummary }) {
  const t = useTranslations("file");
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <StatTile
        label={t("summary.values")}
        icon={Layers}
        value={summary.total}
        hint={<OriginCounts origins={summary.origins} />}
      />
      <StatTile
        label={t("toCheck")}
        icon={ClipboardCheck}
        value={summary.toCheck}
        highlighted={summary.toCheck > 0}
        hint={
          summary.toCheck > 0
            ? t("summary.waiting", { count: summary.toCheck })
            : t("summary.nothing")
        }
      />
    </div>
  );
}

/** The values by origin, each origin in its underline and icon: the page's legend too. */
function OriginCounts({ origins }: { origins: FileSummary["origins"] }) {
  const t = useTranslations("file");
  const tProvenance = useTranslations("provenance");
  return (
    <ul
      aria-label={tProvenance("legend")}
      className="flex flex-wrap gap-x-4 gap-y-1"
    >
      {origins.map(({ kind, count }) => (
        <li key={kind}>
          {t.rich("summary.origin", {
            origin: tProvenance(`kind.${kind}`),
            count,
            name: (chunks) => (
              <>
                <span className={cn(underline, origin[kind].line)}>
                  {chunks}
                </span>
                <OriginIcon kind={kind} />
              </>
            ),
          })}
        </li>
      ))}
    </ul>
  );
}

/** A category's values, those to check first; a dismissed one leaves its card. */
function CategoryCard({
  title,
  icon,
  facts,
  catalog,
  corrected,
  onCorrected,
  onFocused,
}: {
  title: string;
  icon: LucideIcon;
  facts: S["FactItem"][];
  catalog: S["OnboardingCatalog"];
  corrected: string | undefined;
  onCorrected: (id: string) => void;
  onFocused: () => void;
}) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const label = useLabel();
  return (
    <section aria-labelledby={id}>
      <Card>
        <CardHead icon={icon} title={title} titleId={id} titleRef={heading} />
        <CardContent className="pt-1">
          <div role="list" className="flex flex-col divide-y divide-border">
            <LeavingList
              focusFallback={() => heading.current}
              entries={fileRows(facts).map((row) => {
                const fact = row.kind === "value" ? row.fact : row.shown;
                const question = questionFor(fact, catalog);
                return {
                  key: row.id,
                  node:
                    row.kind === "value" ? (
                      <FactRow
                        fact={row.fact}
                        label={label(row.key)}
                        question={question}
                        focus={row.fact.id === corrected}
                        onFocused={onFocused}
                        onCorrected={onCorrected}
                      />
                    ) : (
                      <SeriesRow
                        row={row}
                        label={label(row.key)}
                        question={question}
                        focusId={corrected}
                        onFocused={onFocused}
                        onCorrected={onCorrected}
                      />
                    ),
                };
              })}
            />
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
