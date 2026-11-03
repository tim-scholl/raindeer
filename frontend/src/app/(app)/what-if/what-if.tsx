"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, type ReactNode } from "react";

import { Timestamp } from "@/components/objects/values";
import { PageTitle } from "@/components/shell/page-title";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

type S = components["schemas"];

// The API's `ScenarioType`; phase 6 brings their catalog specs and the form.
const types: S["ScenarioType"][] = [
  "take_job",
  "job_ends",
  "move_or_rent_change",
  "household_change",
];

const card = "rounded-[14px] border border-border bg-card";

/** What if, after WhatIf.dc.html: the scenario types as coming and `GET /v1/scenarios`. */
export function WhatIf() {
  const t = useTranslations("whatIf");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => unwrap(api.GET("/v1/scenarios")),
  });
  const view = query.data;
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <PageTitle>{t("title")}</PageTitle>
        <p className="text-secondary-foreground">{t("intro")}</p>
      </header>
      {!view ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <p role="status">{t("loading")}</p>
        )
      ) : (
        view.scenarios.length > 0 && (
          <Card title={t("savedTitle")}>
            <ul>
              {view.scenarios.map((scenario) => (
                <li
                  key={scenario.id}
                  className="flex flex-wrap items-baseline justify-between gap-2 border-t border-border py-3"
                >
                  <span className="font-medium">
                    {t(`type.${scenario.type}.title`)}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    {t(`status.${scenario.status}`)} ·{" "}
                    <Timestamp value={scenario.created_at} />
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )
      )}
      <Card title={t("comingTitle")}>
        <p className="text-secondary-foreground">{t("coming")}</p>
        <ul>
          {types.map((type) => (
            <li
              key={type}
              className="flex items-start justify-between gap-3 border-t border-border py-3"
            >
              <div className="flex flex-col gap-0.5">
                <h3 className="font-medium">{t(`type.${type}.title`)}</h3>
                <p className="text-sm text-secondary-foreground">
                  {t(`type.${type}.body`)}
                </p>
              </div>
              <span className="shrink-0 rounded-full bg-muted px-2.5 py-0.5 text-xs font-semibold">
                {t("soon")}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={`${card} flex max-w-3xl flex-col gap-3 px-6 pt-5 pb-3`}
    >
      <h2 id={id} className="font-heading text-xl font-medium">
        {title}
      </h2>
      {children}
    </section>
  );
}
