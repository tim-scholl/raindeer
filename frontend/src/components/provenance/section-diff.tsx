"use client";

import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

type S = components["schemas"];

// Finlex's language codes as the `lang` the cited text is read in.
const lang: Record<S["Language"], string> = { fin: "fi", swe: "sv" };

/**
 * The difference between two wordings of a section, in the law's own words (task 13.2's
 * `SectionVersionDiff`). An insertion is underlined and a deletion struck through, and each is
 * named for a screen reader, so no change is told by colour alone (WCAG 1.4.1). Says nothing
 * about what a change means.
 */
export function SectionDiff({ diff }: { diff: S["SectionVersionDiff"] }) {
  const t = useTranslations("provenance.section.diff");
  const format = useValueFormat();
  const language = lang[diff.language];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm font-medium">
        {t("title", {
          older: format.date(diff.older.valid_from),
          newer: format.date(diff.newer.valid_from),
        })}
      </p>
      {!diff.changed ? (
        <p className="text-sm text-muted-foreground">{t("unchanged")}</p>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">{t("legend")}</p>
          <div className="flex flex-col gap-3 rounded-xl bg-secondary px-4 py-3 leading-relaxed">
            {diff.heading.length > 0 && (
              <h4 lang={language} className="type-item">
                <Runs runs={diff.heading} />
              </h4>
            )}
            {diff.subsections.map((subsection) => (
              <Subsection
                key={subsection.number}
                subsection={subsection}
                language={language}
              />
            ))}
          </div>
          {/* The API matches by position: a subsection put in the middle shows the rest as changed. */}
          <p className="text-sm text-muted-foreground">{t("byPosition")}</p>
        </>
      )}
    </div>
  );
}

function Subsection({
  subsection,
  language,
}: {
  subsection: S["SubsectionDiff"];
  language: string;
}) {
  const t = useTranslations("provenance.section.diff");
  return (
    <div data-slot="subsection-diff" className="flex flex-col gap-1">
      {/* The label is the interface's language; only the runs below are the law's. */}
      <p className="flex flex-wrap items-center gap-2 text-xs font-medium text-muted-foreground">
        <span>{t("subsection", { number: subsection.number })}</span>
        <span className="rounded-sm border border-border px-1.5">
          {t(`change.${subsection.change}`)}
        </span>
      </p>
      <p lang={language}>
        <Runs runs={subsection.runs} />
      </p>
    </div>
  );
}

function Runs({ runs }: { runs: S["DiffRun"][] }) {
  const t = useTranslations("provenance.section.diff");
  // The labels are the interface's words inside the law's text (WCAG 3.1.2).
  const locale = useLocale();
  return runs.map((run, index): ReactNode => {
    if (run.kind === "equal") return <span key={index}>{run.text}</span>;
    const inserted = run.kind === "insert";
    const Mark = inserted ? "ins" : "del";
    return (
      <Mark
        key={index}
        className={cn(
          "rounded-sm px-0.5",
          inserted
            ? "bg-success text-success-foreground underline decoration-2 underline-offset-2"
            : "bg-danger text-danger-foreground line-through decoration-2",
        )}
      >
        <span lang={locale} className="sr-only">
          {t(inserted ? "insertedStart" : "deletedStart")}{" "}
        </span>
        {run.text}
        <span lang={locale} className="sr-only">
          {" "}
          {t(inserted ? "insertedEnd" : "deletedEnd")}{" "}
        </span>
      </Mark>
    );
  });
}
