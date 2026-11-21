"use client";

import { useQuery } from "@tanstack/react-query";
import { GraduationCap } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type Ref } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Amount } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { TraceDisclosure } from "@/components/trace/trace";
import { Button } from "@/components/ui/button";
import { Card, CardHead } from "@/components/ui/card";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

import { AidEditor } from "./aid-editor";
import { MonthsTable } from "./months-table";
import { Verdict } from "./verdict";
import { WhatIfControls } from "./what-if-controls";

type S = components["schemas"];

/**
 * The study grant's income limit for students, on Benefits (ADR-0034, task 12.3): the income
 * counted so far against the limit, what is left, the year month by month with each value's
 * provenance, what Kela would recover and which months to cancel or return by the return date, the
 * calculation, the months of aid to edit and the what-if controls. Every figure and date is from
 * `GET /v1/study-aid` (for `?year=` when the link has one); the card is not shown to someone it doesn't apply to, or while the view
 * loads or fails (Benefits' own states carry the page).
 */
export function StudyAidCard() {
  // A link from Now's last-year finding carries `?year=`: only an integer year counts.
  const [year] = useState(() =>
    typeof window === "undefined"
      ? null
      : yearOf(new URLSearchParams(window.location.search).get("year")),
  );
  const view = useQuery({
    queryKey: year === null ? ["study-aid"] : ["study-aid", year],
    queryFn: () =>
      unwrap(
        api.GET("/v1/study-aid", {
          params: { query: year === null ? {} : { year } },
        }),
      ),
    retry: false,
  });
  const data = view.data;
  // A link from Now (`/benefits#study-aid`) arrives before the card exists: scroll to it once.
  const card = useRef<HTMLElement>(null);
  const linked = useRef(false);
  const shown = !!data?.applies && !!data.result;
  useEffect(() => {
    if (!shown || linked.current) return;
    linked.current = true;
    if (window.location.hash !== "#study-aid") return;
    card.current?.scrollIntoView();
    card.current?.focus({ preventScroll: true });
  }, [shown]);
  if (!data?.applies || !data.result) return null;
  return <Body ref={card} view={data} result={data.result} />;
}

/** `?year=` as an integer year, or null (the current year). */
function yearOf(value: string | null): number | null {
  return value !== null && /^\d{4}$/.test(value) ? Number(value) : null;
}

function Body({
  view,
  result,
  ref,
}: {
  view: S["StudyAidView"];
  result: S["StudyAidResultView"];
  ref: Ref<HTMLElement>;
}) {
  const t = useTranslations("benefits.studyAid");
  const heading = useId();
  const figures = view.reason === null ? result : null;
  const noAid = view.reason === "no_aid_months";
  // A student with no aid months starts at the editor; otherwise it is one button away.
  const [editing, setEditing] = useState(noAid);
  const [saved, setSaved] = useState(false);
  // The editor replaces the Edit button and the button replaces the editor: focus follows, so it
  // never falls to the page. Into the editor only once the student has opened it.
  const editButton = useRef<HTMLButtonElement>(null);
  const [opened, setOpened] = useState(false);
  const toButton = useRef(false);
  useEffect(() => {
    if (editing || !toButton.current) return;
    toButton.current = false;
    editButton.current?.focus();
  }, [editing]);
  const close = (didSave: boolean) => {
    toButton.current = true;
    setSaved(didSave);
    setEditing(false);
  };
  const recovered = figures?.recovery?.months.length ?? 0;
  const [tone, status]: [StatusTone, string] = !figures
    ? ["neutral", t("status.none")]
    : recovered > 0
      ? ["warning", t("status.atRisk")]
      : ["success", t("status.within")];
  // The months as recorded: the editor starts again when they change.
  const recorded = result.months
    .map((m) => `${m.month}:${m.aid.value.cents}`)
    .join(",");
  return (
    <section
      ref={ref}
      id="study-aid"
      tabIndex={-1}
      aria-labelledby={heading}
      className="max-w-3xl scroll-mt-4 rounded-2xl"
    >
      <Card className="gap-4 pb-card">
        <CardHead
          icon={GraduationCap}
          eyebrow={t("year", { year: view.year })}
          title={t("title")}
          titleId={heading}
          aside={<StatusChip tone={tone}>{status}</StatusChip>}
          className="items-center"
        />
        <div className="flex flex-col gap-5 px-card">
          <p className="text-secondary-foreground">{t("intro")}</p>
          {noAid && <p>{t("noAid", { year: view.year })}</p>}
          {view.reason === "missing_parameter" && (
            <p>{t("missingParameter", { year: view.year })}</p>
          )}
          {figures && <Figures view={view} result={figures} />}
          {figures && <MonthsTable months={figures.months} year={view.year} />}
          {figures && (
            <TraceDisclosure
              trace={figures.trace}
              label={t("trace", { year: view.year })}
            />
          )}
          <p className="text-sm text-muted-foreground">{t("notModelled")}</p>
          <div className="flex flex-col gap-4 border-t border-border pt-5">
            {editing ? (
              <AidEditor
                year={view.year}
                months={result.months}
                focusOnOpen={opened}
                onSaved={() => close(true)}
                onCancel={() => close(false)}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  type="button"
                  ref={editButton}
                  variant="outline"
                  onClick={() => {
                    setSaved(false);
                    setOpened(true);
                    setEditing(true);
                  }}
                >
                  {t("edit")}
                </Button>
                {saved && (
                  <p
                    role="status"
                    className="text-sm text-secondary-foreground"
                  >
                    {t("saved")}
                  </p>
                )}
              </div>
            )}
          </div>
          {figures && (
            <div className="border-t border-border pt-5">
              <WhatIfControls
                key={recorded}
                year={view.year}
                result={figures}
                returnBy={view.return_by}
              />
            </div>
          )}
        </div>
      </Card>
    </section>
  );
}

/** Income so far against the limit, as a bar and as figures, and what it means. */
function Figures({
  view,
  result,
}: {
  view: S["StudyAidView"];
  result: S["StudyAidResultView"];
}) {
  const t = useTranslations("benefits.studyAid");
  const format = useValueFormat();
  const { limit, headroom, counted_so_far: counted, projection } = result;
  return (
    <div className="flex flex-col gap-4">
      {limit && (
        <Bar
          counted={counted.value.cents}
          projection={projection.value.cents}
          limit={limit.value.cents}
          tolerance={result.tolerance?.value.cents ?? 0}
          label={t("bar.label", {
            counted: format.amount(counted.value),
            projection: format.amount(projection.value),
            limit: format.amount(limit.value),
          })}
        />
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <StatTile
          label={t("tiles.counted")}
          value={<Amount value={counted.value} />}
          hint={<ProvenanceBadge kind={counted.provenance} />}
        />
        {limit && (
          <StatTile
            label={t("tiles.limit", { count: result.aid_months })}
            value={<Amount value={limit.value} />}
            hint={<ProvenanceBadge kind={limit.provenance} />}
          />
        )}
        {headroom && (
          <StatTile
            label={t("tiles.headroom")}
            value={<Amount value={headroom.value} />}
            hint={<ProvenanceBadge kind={headroom.provenance} />}
          />
        )}
        <StatTile
          label={t("tiles.projection", { year: view.year })}
          value={<Amount value={projection.value} />}
          hint={<ProvenanceBadge kind={projection.provenance} />}
        />
      </div>
      {result.estimate && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-secondary-foreground">
          {t("estimate", {
            pay: format.amount(result.estimate.value, "eur_per_month"),
          })}
          <ProvenanceBadge kind={result.estimate.provenance} />
        </p>
      )}
      <Verdict result={result} returnBy={view.return_by} />
    </div>
  );
}

/**
 * Income counted so far (solid), the year projected (hatched) and the limit (a mark), to one
 * scale. A picture of the figures beside it, named for assistive technology by its `label`; the
 * lengths are the one thing computed here, and nothing in them is shown as a figure.
 */
function Bar({
  counted,
  projection,
  limit,
  tolerance,
  label,
}: {
  counted: number;
  projection: number;
  limit: number;
  tolerance: number;
  label: string;
}) {
  const t = useTranslations("benefits.studyAid.bar");
  const scale = Math.max(1, counted, projection, limit + tolerance);
  const at = (cents: number) => `${Math.min(100, (cents / scale) * 100)}%`;
  return (
    <div className="flex flex-col gap-2">
      <div
        role="img"
        aria-label={label}
        className="relative h-3 rounded-full bg-muted ring-1 ring-border ring-inset"
      >
        <span
          className="absolute inset-y-0 left-0 rounded-full bg-[repeating-linear-gradient(135deg,var(--warning),var(--warning)_4px,transparent_4px,transparent_8px)]"
          style={{ width: at(projection) }}
        />
        <span
          className="absolute inset-y-0 left-0 rounded-full bg-primary"
          style={{ width: at(counted) }}
        />
        <span
          className="absolute -inset-y-1 w-0.5 bg-foreground"
          style={{ left: at(limit) }}
        />
      </div>
      <ul
        aria-hidden
        className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground"
      >
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-primary" />
          {t("counted")}
        </li>
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-warning ring-1 ring-warning-foreground/40" />
          {t("projected")}
        </li>
        <li className="flex items-center gap-1.5">
          <span className="h-3 w-0.5 bg-foreground" />
          {t("limit")}
        </li>
      </ul>
    </div>
  );
}
