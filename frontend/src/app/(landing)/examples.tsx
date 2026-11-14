"use client";

// A client module: the origin marks it uses come from one (components/provenance/origin.tsx).
import { CalendarDays, Coins, PenLine } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, type ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import {
  origin,
  OriginIcon,
  OriginLegend,
  underline,
} from "@/components/provenance/origin";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import type { IconTileTone } from "@/components/ui/icon-tile";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { example } from "./example";

type S = components["schemas"];

/**
 * A pictured card: the app's card with an "Example" badge. It does nothing (no link, no button):
 * it shows the TEST persona's fixture values, never a user's or a model's (ADR-0030).
 */
function ExampleCard({
  icon,
  tone,
  eyebrow,
  title,
  children,
}: {
  icon: typeof Coins;
  tone?: IconTileTone;
  eyebrow: ReactNode;
  title: ReactNode;
  children: ReactNode;
}) {
  const t = useTranslations("landing.example");
  const titleId = useId();
  return (
    <Card role="article" aria-labelledby={titleId}>
      <CardHead
        icon={icon}
        tone={tone}
        eyebrow={eyebrow}
        title={title}
        level={3}
        titleId={titleId}
        aside={<Badge variant="brand">{t("badge")}</Badge>}
      />
      <CardContent>{children}</CardContent>
    </Card>
  );
}

/** A value with its origin on it, as the decision screen shows one (ADR-0031). */
function Sourced({
  kind,
  children,
}: {
  kind: S["ProvenanceKind"];
  children: ReactNode;
}) {
  // A long amount ("455,00 € kuukaudessa") may wrap at a plain space, as a narrow card needs it
  // to (the number and the euro sign keep their no-break space); the word joiner keeps the
  // origin's icon on the line of the last word.
  return (
    <span>
      <span className={cn(underline, origin[kind].line)}>{children}</span>
      {"⁠"}
      <OriginIcon kind={kind} />
    </span>
  );
}

function DecisionExample() {
  const t = useTranslations("landing.example.decision");
  const format = useValueFormat();
  const { decisionDate, before, now } = example.decision;
  return (
    <ExampleCard
      icon={Coins}
      eyebrow={t("eyebrow", { date: format.date(decisionDate) })}
      title={t("title")}
    >
      {/* The tile is the container, so a long amount stays inside a narrow card. */}
      <dl className="@container flex flex-col gap-1">
        <dt className="type-small text-muted-foreground">
          {t("from", { date: format.date(now.period.start) })}
        </dt>
        <dd className="type-display-fit">
          <Sourced kind="document">
            {format.amount(now.amount, "eur_per_month")}
          </Sourced>
        </dd>
        <dt className="type-small mt-2 text-muted-foreground">
          {t("before", { month: format.month(before.period.start) })}
        </dt>
        <dd className="type-item">
          <Sourced kind="document">
            {format.amount(before.amount, "eur_per_month")}
          </Sourced>
        </dd>
      </dl>
      <OriginLegend origins={["document"]} />
    </ExampleCard>
  );
}

function DeadlineExample() {
  const t = useTranslations("landing.example.deadline");
  const format = useValueFormat();
  const { dueDate, servedOn, periodDays } = example.deadline;
  return (
    <ExampleCard
      icon={CalendarDays}
      tone="warning"
      eyebrow={t("eyebrow")}
      title={t("title")}
    >
      <dl className="flex flex-col gap-1">
        <dt className="type-small text-muted-foreground">{t("due")}</dt>
        <dd className="type-section">
          <Sourced kind="calculated">
            <time dateTime={dueDate}>{format.date(dueDate)}</time>
          </Sourced>
        </dd>
      </dl>
      <p className="type-small text-muted-foreground">
        {t("basis", { served: format.date(servedOn), days: periodDays })}
      </p>
      <OriginLegend origins={["calculated"]} />
    </ExampleCard>
  );
}

function DraftExample() {
  const t = useTranslations("landing.example.draft");
  return (
    <ExampleCard icon={PenLine} eyebrow={t("eyebrow")} title={t("title")}>
      <p className="type-small text-muted-foreground">{t("body")}</p>
    </ExampleCard>
  );
}

/** The product pictured: a decision explained, its deadline counted, the reply drafted. */
export function Examples({ className }: { className?: string }) {
  const t = useTranslations("landing.example");
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      data-example
      className={cn("flex flex-col gap-3", className)}
    >
      <div className="flex flex-col gap-0.5">
        <h2 id={headingId} className="type-eyebrow text-hero-muted-foreground">
          {t("title")}
        </h2>
        <p className="type-small text-hero-muted-foreground">{t("note")}</p>
      </div>
      <div className="motion-stagger flex flex-col gap-3">
        <DecisionExample />
        <DeadlineExample />
        <DraftExample />
      </div>
    </section>
  );
}
