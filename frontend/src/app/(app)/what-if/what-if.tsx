"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { Amount, Timestamp } from "@/components/objects/values";
import { PageTitle } from "@/components/shell/page-title";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { ScenarioForm } from "./form";
import { card } from "./result";
import { SavedScenario } from "./saved";

type S = components["schemas"];
type View =
  | { kind: "none" }
  | { kind: "form"; type: S["ScenarioType"] }
  | { kind: "saved"; id: string; justSaved: boolean };

/**
 * What if, after WhatIf.dc.html: pick a type, fill in the form the catalog's spec describes, see
 * the result as you type, save it, open saved ones and confirm them once the change has happened
 * (ADR-0029).
 */
export function WhatIf() {
  const t = useTranslations("whatIf");
  const tErrors = useTranslations("errors");
  const [view, setView] = useState<View>({ kind: "none" });
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  const scenarios = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => unwrap(api.GET("/v1/scenarios")),
  });
  // The form's defaults come from the file; without it the form just starts empty.
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
  });
  const types = catalog.data?.scenario_types;
  return (
    <div className="flex flex-col gap-6">
      <header className="flex max-w-3xl flex-col gap-1">
        <PageTitle>{t("title")}</PageTitle>
        <p className="text-secondary-foreground">{t("intro")}</p>
      </header>
      {!types ? (
        catalog.isError ? (
          <p role="alert">{tErrors(errorKey(catalog.error))}</p>
        ) : (
          <p role="status">{t("loading")}</p>
        )
      ) : view.kind === "saved" ? (
        <SavedScenario
          id={view.id}
          catalog={types}
          justSaved={view.justSaved}
          onBack={() => setView({ kind: "none" })}
        />
      ) : (
        <>
          <Card title={t("pickTitle")}>
            <ul className="grid gap-3 pb-3 sm:grid-cols-2">
              {types.map((entry) => (
                <TypeButton
                  key={entry.code}
                  type={entry.code}
                  available={entry.spec !== null}
                  pressed={view.kind === "form" && view.type === entry.code}
                  onPick={() => setView({ kind: "form", type: entry.code })}
                />
              ))}
            </ul>
          </Card>
          {view.kind === "form" &&
            (() => {
              const spec = types.find((e) => e.code === view.type)?.spec;
              if (!spec) return null;
              if (file.isLoading) return <p role="status">{t("loading")}</p>;
              return (
                <ScenarioForm
                  key={view.type}
                  type={view.type}
                  spec={spec}
                  facts={file.data?.facts ?? []}
                  onSaved={(id) =>
                    setView({ kind: "saved", id, justSaved: true })
                  }
                />
              );
            })()}
        </>
      )}
      {view.kind !== "saved" &&
        (scenarios.data ? (
          scenarios.data.scenarios.length > 0 && (
            <Card title={t("savedTitle")}>
              <ul>
                {scenarios.data.scenarios.map((scenario) => (
                  <SavedItem
                    key={scenario.id}
                    scenario={scenario}
                    onOpen={() =>
                      setView({
                        kind: "saved",
                        id: scenario.id,
                        justSaved: false,
                      })
                    }
                  />
                ))}
              </ul>
            </Card>
          )
        ) : scenarios.isError ? (
          <p role="alert">{tErrors(errorKey(scenarios.error))}</p>
        ) : null)}
    </div>
  );
}

function TypeButton({
  type,
  available,
  pressed,
  onPick,
}: {
  type: S["ScenarioType"];
  available: boolean;
  pressed: boolean;
  onPick: () => void;
}) {
  const t = useTranslations("whatIf");
  return (
    <li>
      <button
        type="button"
        aria-pressed={pressed}
        disabled={!available}
        onClick={onPick}
        className={cn(
          "flex h-full w-full flex-col items-start gap-0.5 rounded-[10px] border border-input bg-card px-4 py-3 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-60",
          pressed && "border-primary bg-primary/5",
        )}
      >
        <span className="flex w-full items-start justify-between gap-3">
          <span className="font-medium">{t(`type.${type}.title`)}</span>
          {!available && (
            <span className="shrink-0 rounded-full bg-muted px-2.5 py-0.5 text-xs font-semibold">
              {t("soon")}
            </span>
          )}
        </span>
        <span className="text-sm text-secondary-foreground">
          {t(`type.${type}.body`)}
        </span>
      </button>
    </li>
  );
}

/** One saved scenario: what it is, when it was calculated and its headline, opening on a click. */
function SavedItem({
  scenario,
  onOpen,
}: {
  scenario: S["ScenarioItem"];
  onOpen: () => void;
}) {
  const t = useTranslations("whatIf");
  return (
    <li className="border-t border-border">
      <button
        type="button"
        onClick={onOpen}
        className="flex min-h-11 w-full flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-3 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <span className="font-medium">{t(`type.${scenario.type}.title`)}</span>
        <span className="flex flex-col text-sm text-muted-foreground sm:items-end">
          <span>
            {t(`status.${scenario.status}`)} ·{" "}
            {t.rich("saved.computed", {
              when: () => <Timestamp value={scenario.computed_at} />,
            })}
          </span>
          {scenario.total_difference && (
            <span>
              {t.rich("saved.total", {
                amount: () => (
                  <Amount value={scenario.total_difference!.value} />
                ),
              })}
            </span>
          )}
        </span>
      </button>
    </li>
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
