"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import type { ReactElement } from "react";

import { useValueFormat } from "@/components/objects/format";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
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
        className="w-full overflow-y-auto sm:max-w-md"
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
  const header = (title: string) => (
    <SheetHeader className="pr-14">
      <SheetTitle>{title}</SheetTitle>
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
  const flags = [
    data.temporary && t("section.temporary"),
    data.repealed && t("section.repealed"),
    data.validity_uncertain && t("section.uncertain"),
    data.superseded_at !== null && t("section.superseded"),
  ].filter(Boolean);
  return (
    <>
      {header(
        t("section.title", { label: data.label, statute: data.statute_id }),
      )}
      <div className="flex flex-col gap-3 px-4 pb-6">
        <div lang={lang[data.language]} className="flex flex-col gap-3">
          <p className="text-muted-foreground">{data.statute_title}</p>
          {data.chapter_heading && (
            <p className="text-muted-foreground">{data.chapter_heading}</p>
          )}
          {data.heading && <h3 className="font-semibold">{data.heading}</h3>}
          {data.subsections.map((text, index) => (
            <p key={index}>{text}</p>
          ))}
        </div>
        <p className="text-muted-foreground">
          {data.valid_to === null
            ? t("section.validFrom", { date: format.date(data.valid_from) })
            : // `valid_to` is the first day the section no longer applies (corpus/history.py).
              t("section.validUntil", {
                from: format.date(data.valid_from),
                to: format.date(data.valid_to),
              })}
          {flags.map((flag) => ` · ${flag}`)}
        </p>
        {asOf && (
          <p className="text-muted-foreground">
            {t("section.citedAsOf", { date: format.date(asOf) })}
          </p>
        )}
        {data.finlex && (
          <a
            href={data.finlex.url}
            target="_blank"
            rel="noopener noreferrer"
            className="w-fit font-medium"
          >
            {t("section.finlex")}
          </a>
        )}
      </div>
    </>
  );
}
