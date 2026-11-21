"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, ExternalLink } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState, type ReactElement } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Button, buttonVariants } from "@/components/ui/button";
import { IconTile } from "@/components/ui/icon-tile";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

import { SectionDiff } from "./section-diff";

type S = components["schemas"];
type Summary = S["SectionVersionSummary"];
type Translate = ReturnType<typeof useTranslations<"provenance">>;

// Finlex's language codes as the `lang` the cited text is read in.
const lang: Record<S["Language"], string> = { fin: "fi", swe: "sv" };

/**
 * `children` opens section version `id` (`GET /v1/corpus/section-versions/{id}`); `asOf`, a
 * citation's day, says which day's wording the claim reads (ADR-0024).
 */
export function SectionVersionSheet({
  id,
  asOf,
  children,
}: {
  id: string;
  asOf?: string;
  children: ReactElement;
}) {
  const t = useTranslations("provenance");
  return (
    <Sheet>
      <SheetTrigger asChild>{children}</SheetTrigger>
      <SheetContent
        closeLabel={t("close")}
        aria-describedby={undefined}
        className="overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-md"
      >
        <SectionText id={id} asOf={asOf} />
      </SheetContent>
    </Sheet>
  );
}

/** What to know about a version before relying on it, each as a chip's text and tone. */
function flagsOf(version: Summary, t: Translate): [string, StatusTone][] {
  const flags: [string, StatusTone][] = [];
  if (version.temporary) flags.push([t("section.temporary"), "info"]);
  if (version.repealed) flags.push([t("section.repealed"), "warning"]);
  if (version.validity_uncertain)
    flags.push([t("section.uncertain"), "warning"]);
  if (version.superseded_at !== null)
    flags.push([t("section.superseded"), "info"]);
  return flags;
}

/** When a version applies; `valid_to` is the first day it no longer does (corpus/history.py). */
function applies(
  version: Summary,
  t: Translate,
  format: ReturnType<typeof useValueFormat>,
): string {
  return version.valid_to === null
    ? t("section.validFrom", { date: format.date(version.valid_from) })
    : t("section.validUntil", {
        from: format.date(version.valid_from),
        to: format.date(version.valid_to),
      });
}

function SectionText({ id, asOf }: { id: string; asOf?: string }) {
  const t = useTranslations("provenance");
  const format = useValueFormat();
  const { data, isError } = useQuery({
    queryKey: ["section-version", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/corpus/section-versions/{section_version_id}", {
          params: { path: { section_version_id: id } },
        }),
      ),
  });
  // The statute's name above the title, in the language the law is cited in.
  const header = (title: string, statute?: string) => (
    <SheetHeader className="flex-row items-start gap-3 pr-14">
      <IconTile icon={BookOpen} />
      <div className="flex min-w-0 flex-col gap-0.5">
        {statute && data && (
          <span
            lang={lang[data.language]}
            className="type-eyebrow text-muted-foreground"
          >
            {statute}
          </span>
        )}
        <SheetTitle>{title}</SheetTitle>
      </div>
    </SheetHeader>
  );
  if (isError)
    return (
      <>
        {header(t("section.loadingTitle"))}
        <p role="alert" className="px-4">
          {t("error")}
        </p>
      </>
    );
  if (!data)
    return (
      <>
        {header(t("section.loadingTitle"))}
        <p role="status" className="px-4">
          {t("loading")}
        </p>
      </>
    );
  const flags = flagsOf(data, t);
  return (
    <>
      {header(
        t("section.title", { label: data.label, statute: data.statute_id }),
        data.statute_title,
      )}
      <div className="motion-enter flex flex-col gap-4 px-4 pb-6">
        {flags.length > 0 && (
          <ul className="flex flex-wrap gap-2">
            {flags.map(([text, tone]) => (
              <li key={text}>
                <StatusChip tone={tone}>{text}</StatusChip>
              </li>
            ))}
          </ul>
        )}
        <div
          data-slot="section-text"
          lang={lang[data.language]}
          className="flex flex-col gap-3 rounded-xl bg-secondary px-4 py-3 leading-relaxed"
        >
          {data.chapter_heading && (
            <p className="text-sm text-secondary-foreground">
              {data.chapter_heading}
            </p>
          )}
          {data.heading && <h3 className="type-item">{data.heading}</h3>}
          {data.subsections.map((text, index) => (
            <p key={index}>{text}</p>
          ))}
        </div>
        <p className="text-sm text-muted-foreground">
          {applies(data, t, format)}
        </p>
        {asOf && (
          <p className="text-sm text-muted-foreground">
            {t("section.citedAsOf", { date: format.date(asOf) })}
          </p>
        )}
        <SectionHistory id={id} asOf={asOf} />
        {data.finlex && (
          <>
            {/* finlex.fi, not the open data API: it has no page per version (task 9.6). */}
            <a
              href={data.finlex.page_url}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonVariants({
                variant: "outline",
                className: "w-fit",
              })}
            >
              {t("section.finlex")}
              <ExternalLink aria-hidden />
            </a>
            <p className="text-sm text-muted-foreground">
              {t("section.finlexToday")}
            </p>
          </>
        )}
      </div>
    </>
  );
}

/**
 * The section's other wordings and the difference to one of them (task 13.4, D10): the previous
 * version by default, any other on request. Dates are the API's, compared as text, never computed.
 */
function SectionHistory({ id, asOf }: { id: string; asOf?: string }) {
  const t = useTranslations("provenance");
  const format = useValueFormat();
  const headingId = useId();
  const selectId = useId();
  const [chosen, setChosen] = useState<string | null>(null);
  const versions = useQuery({
    queryKey: ["section-versions", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/corpus/section-versions/{section_version_id}/versions", {
          params: { path: { section_version_id: id } },
        }),
      ),
  });
  // Without a citation's day the version in force today stands in: the server's today, not the browser's.
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/v1/me")),
    enabled: asOf === undefined,
  });
  const list = versions.data?.versions ?? [];
  const shown = list.find((version) => version.id === id);
  const previous = shown && previousOf(list, shown);
  const against = chosen ?? previous?.id ?? "";
  const diff = useQuery({
    queryKey: ["section-diff", id, against],
    queryFn: () =>
      unwrap(
        api.GET("/v1/corpus/section-versions/{section_version_id}/diff", {
          params: {
            path: { section_version_id: id },
            query: { against },
          },
        }),
      ),
    enabled: against !== "",
  });
  if (versions.isError)
    return (
      <p role="alert" className="text-sm">
        {t("error")}
      </p>
    );
  if (!shown || list.length < 2) return null;
  const others = list.filter((version) => version.id !== id);
  // A replaced wording is no one's "previous version"; with nothing else there is nothing to compare.
  const comparable = others.some((version) => version.superseded_at === null);
  const reference = asOf ?? me.data?.today;
  const newer = reference ? newerOf(list, shown, reference) : undefined;
  const option = (version: Summary) => {
    const range = applies(version, t, format);
    const note =
      version.id === previous?.id
        ? t("section.compare.previous")
        : version.superseded_at !== null
          ? t("section.superseded")
          : null;
    return note ? t("section.compare.option", { range, note }) : range;
  };
  return (
    <>
      <section className="flex flex-col gap-2">
        <h3 className="type-item">{t("section.versions.title")}</h3>
        <ul
          aria-label={t("section.versions.title")}
          className="flex flex-col gap-2"
        >
          {list.map((version) => (
            <li
              key={version.id}
              className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"
            >
              <span>{applies(version, t, format)}</span>
              {version.id === id && (
                <StatusChip tone="neutral">
                  {t("section.versions.current")}
                </StatusChip>
              )}
              {flagsOf(version, t).map(([text, tone]) => (
                <StatusChip key={text} tone={tone}>
                  {text}
                </StatusChip>
              ))}
            </li>
          ))}
        </ul>
      </section>
      {comparable && (
        <section aria-labelledby={headingId} className="flex flex-col gap-3">
          <h3 id={headingId} className="type-item">
            {t("section.compare.title")}
          </h3>
          {newer && (
            <p className="flex flex-wrap items-center gap-x-2 text-sm">
              {t("section.compare.newerLine", {
                date: format.date(newer.valid_from),
              })}
              <Button
                variant="link"
                className="h-auto min-h-6 p-0"
                onClick={() => setChosen(newer.id)}
              >
                {t("section.compare.newerAction")}
              </Button>
            </p>
          )}
          <div className="flex flex-col gap-1">
            <label htmlFor={selectId} className="text-sm font-medium">
              {t("section.compare.label")}
            </label>
            <select
              id={selectId}
              value={against}
              onChange={(event) => setChosen(event.target.value)}
              className="min-h-11 w-full rounded-[10px] border border-input bg-card px-3"
            >
              {against === "" && (
                <option value="" disabled>
                  {t("section.compare.choose")}
                </option>
              )}
              {others.map((version) => (
                <option key={version.id} value={version.id}>
                  {option(version)}
                </option>
              ))}
            </select>
          </div>
          {diff.isError ? (
            <p role="alert" className="text-sm">
              {t("section.diff.error")}
            </p>
          ) : diff.data ? (
            <SectionDiff diff={diff.data} />
          ) : (
            against !== "" && (
              <p role="status" className="text-sm">
                {t("loading")}
              </p>
            )
          )}
        </section>
      )}
    </>
  );
}

/**
 * Of wordings that share a first day, the permanent one: a temporary wording that ties with it is
 * a side branch, not the line of the law. `candidates` run in the API's order (first day, id).
 */
function permanentFirst(candidates: Summary[], end: "first" | "last") {
  const edge = end === "first" ? candidates.at(0) : candidates.at(-1);
  if (!edge) return undefined;
  const tied = candidates.filter(
    (version) => version.valid_from === edge.valid_from,
  );
  const permanent = (version: Summary) => !version.temporary;
  return (
    (end === "first" ? tied.find(permanent) : tied.findLast(permanent)) ?? edge
  );
}

/**
 * The wording `shown` took over from, among those no correction replaced: the one that ended on
 * `shown`'s first day, else one in force the day before, else the latest earlier one. A temporary
 * wording that overlaps the permanent chain only wins when nothing permanent fits. ISO dates are
 * compared as text.
 */
function previousOf(versions: Summary[], shown: Summary): Summary | undefined {
  const earlier = versions.filter(
    (version) =>
      version.superseded_at === null && version.valid_from < shown.valid_from,
  );
  const tiers = [
    earlier.filter((version) => version.valid_to === shown.valid_from),
    earlier.filter(
      (version) =>
        version.valid_to === null || version.valid_to >= shown.valid_from,
    ),
  ];
  for (const tier of tiers) {
    const pick = tier.findLast((version) => !version.temporary) ?? tier.at(-1);
    if (pick) return pick;
  }
  return permanentFirst(earlier, "last");
}

/** The first wording applying after `reference` and after `shown` itself, if there is one. */
function newerOf(
  versions: Summary[],
  shown: Summary,
  reference: string,
): Summary | undefined {
  return permanentFirst(
    versions.filter(
      (version) =>
        version.superseded_at === null &&
        version.valid_from > reference &&
        version.valid_from > shown.valid_from,
    ),
    "first",
  );
}
