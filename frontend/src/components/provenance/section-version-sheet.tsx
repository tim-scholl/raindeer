"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, ExternalLink } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactElement } from "react";

import { useValueFormat } from "@/components/objects/format";
import { buttonVariants } from "@/components/ui/button";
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

type S = components["schemas"];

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
  // What to know about this version before relying on it, each as a chip.
  const flags: [string, StatusTone][] = [];
  if (data.temporary) flags.push([t("section.temporary"), "info"]);
  if (data.repealed) flags.push([t("section.repealed"), "warning"]);
  if (data.validity_uncertain) flags.push([t("section.uncertain"), "warning"]);
  if (data.superseded_at !== null)
    flags.push([t("section.superseded"), "info"]);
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
          {data.valid_to === null
            ? t("section.validFrom", { date: format.date(data.valid_from) })
            : // `valid_to` is the first day the section no longer applies (corpus/history.py).
              t("section.validUntil", {
                from: format.date(data.valid_from),
                to: format.date(data.valid_to),
              })}
        </p>
        {asOf && (
          <p className="text-sm text-muted-foreground">
            {t("section.citedAsOf", { date: format.date(asOf) })}
          </p>
        )}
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
