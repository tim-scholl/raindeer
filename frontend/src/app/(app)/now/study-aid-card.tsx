"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLink, GraduationCap } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";

import { linkClass } from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { Amount } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { StatTile } from "@/components/ui/stat-tile";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

import municipalities from "../onboarding/municipalities.json";
import { Section } from "./section";

type S = components["schemas"];

const MUNICIPALITY = "housing.municipality";

// Työmarkkinatori's part-time search (`wt=02`) in the page's language; `m` is the municipality
// code. Verified in a browser 2026-11-21 (task 12.6).
const TYOMARKKINATORI: Record<string, string> = {
  fi: "https://tyomarkkinatori.fi/henkiloasiakkaat/avoimet-tyopaikat",
  en: "https://tyomarkkinatori.fi/en/personal-customers/vacancies",
  sv: "https://tyomarkkinatori.fi/sv/personkunder/lediga-arbetsplatser",
};

/**
 * The study grant on Now for a student with months of aid (ADR-0034, task 12.6): the room left to
 * earn this year before Kela recovers study grant, the projection beneath it, and "Jobs near
 * you". The figures are `GET /v1/study-aid`'s (the `["study-aid"]` query of the other cards); the
 * card shows nothing for someone it doesn't apply to, while the view loads or when it fails.
 */
export function StudyAidNow() {
  const view = useQuery({
    queryKey: ["study-aid"],
    queryFn: () => unwrap(api.GET("/v1/study-aid")),
    retry: false,
  });
  const data = view.data;
  const result = data?.result;
  // The engine's figures are missing without a limit: nothing to lead with then.
  if (!data?.applies || data.reason !== null || !result?.headroom) return null;
  return <Body year={data.year} result={result} headroom={result.headroom} />;
}

function Body({
  year,
  result,
  headroom,
}: {
  year: number;
  result: S["StudyAidResultView"];
  headroom: S["SourcedMoney"];
}) {
  const t = useTranslations("now.studyAid");
  const format = useValueFormat();
  const { excess } = result;
  const recovers = (result.recovery?.months.length ?? 0) > 0;
  return (
    <Section title={t("title", { year })} icon={GraduationCap}>
      <div className="flex flex-col gap-5 pb-3">
        <StatTile
          highlighted
          tone="brand"
          label={t(headroom.value.cents < 0 ? "labelOver" : "label")}
          value={<Amount value={headroom.value} />}
          hint={
            <span className="flex flex-col gap-2">
              {headroom.value.cents < 0 && <span>{t("over")}</span>}
              {excess && (
                <span className="flex flex-wrap items-center gap-2">
                  {excess.value.cents === 0
                    ? t("projectedWithin", { year })
                    : t(recovers ? "projected" : "projectedTolerated", {
                        year,
                        amount: format.amount(excess.value),
                      })}
                  <ProvenanceBadge kind={excess.provenance} />
                </span>
              )}
              <Link href="/benefits#study-aid" className={linkClass}>
                {t("link")}
              </Link>
            </span>
          }
        />
        <JobsNearYou />
      </div>
    </Section>
  );
}

/** The two searches; held back until the file has answered, so the links don't change under her. */
function JobsNearYou() {
  const t = useTranslations("now.studyAid.jobs");
  const locale = useLocale();
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
    retry: false,
  });
  if (file.isPending) return null;
  const municipality = municipalityOf(file.data);
  // The name as the page's language writes it; LinkedIn is always sent the Finnish one.
  const place =
    municipality && (locale === "sv" ? municipality.sv : municipality.fi);
  const tyomarkkinatori = new URL(
    TYOMARKKINATORI[locale] ?? TYOMARKKINATORI.en,
  );
  if (municipality) tyomarkkinatori.searchParams.set("m", municipality.code);
  tyomarkkinatori.searchParams.set("wt", "02");
  const where = municipality ? `${municipality.fi}, Finland` : "Finland";
  const linkedin = `https://www.linkedin.com/jobs/search/?location=${encodeURIComponent(where)}`;
  return (
    <div className="flex flex-col gap-3 border-t border-border pt-4">
      <h3 className="type-item">{t("title")}</h3>
      <p className="text-sm text-secondary-foreground">{t("intro")}</p>
      <ul className="flex flex-col gap-2 text-[15px]">
        <li>
          <ExternalSearch href={tyomarkkinatori.toString()}>
            {place
              ? t("tyomarkkinatori", { place })
              : t("tyomarkkinatoriAnywhere")}
          </ExternalSearch>
        </li>
        <li>
          <ExternalSearch href={linkedin}>
            {place ? t("linkedin", { place }) : t("linkedinAnywhere")}
          </ExternalSearch>
        </li>
      </ul>
    </div>
  );
}

/** A link to another site: a new tab, and said so in words for screen readers. */
function ExternalSearch({
  href,
  children,
}: {
  href: string;
  children: React.ReactNode;
}) {
  const t = useTranslations("now.studyAid.jobs");
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`${linkClass} inline-flex items-center gap-1.5`}
    >
      {children}
      <ExternalLink aria-hidden className="size-4 shrink-0" />
      <span className="sr-only">({t("newTab")})</span>
    </a>
  );
}

/** The municipality of the file's confirmed `housing.municipality`, if it is one on the list. */
function municipalityOf(file: S["FileView"] | undefined) {
  const fact = file?.facts.find(
    (f) => f.key === MUNICIPALITY && f.status === "confirmed",
  );
  const code = fact?.value.type === "code" ? fact.value.value : null;
  return municipalities.find((m) => m.code === code) ?? null;
}
