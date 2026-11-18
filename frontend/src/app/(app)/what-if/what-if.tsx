"use client";

import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { ChatPanel } from "@/components/chat/chat-panel";
import { Timestamp } from "@/components/objects/values";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { PageHeader } from "@/components/ui/page-header";
import { StatusChip } from "@/components/ui/status-chip";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { ScenarioForm } from "./form";
import { draftsOf, type Drafts } from "./inputs";
import { useSigned } from "./result";
import { SavedScenario } from "./saved";
import { SCENARIO_ICON } from "./type-icon";

type S = components["schemas"];
type View =
  | { kind: "none" }
  // `taken`: the inputs a simulation took from a question (D7); `opened` tells two openings apart.
  | { kind: "form"; type: S["ScenarioType"]; taken?: Drafts; opened?: number }
  | { kind: "saved"; id: string; justSaved: boolean };

/**
 * What if, after WhatIf.dc.html: pick a type, fill in the form the catalog's spec describes, see
 * the result as you type, save it, open saved ones and confirm them once the change has happened
 * (ADR-0029). Beside it, or in a sheet on a narrow screen, the assistant answers a change
 * described in words (ADR-0033); a catalog type's answer opens that type's form.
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
  // The server's today: the demo clock's under `just demo-up`, not the browser's.
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/v1/me")),
  });
  const types = catalog.data?.scenario_types;
  const pickId = useId();
  const openInForm = (simulation: S["CatalogSimulationView"]) => {
    const spec = types?.find((e) => e.code === simulation.type)?.spec;
    if (!spec) return false;
    setView({
      kind: "form",
      type: simulation.type,
      taken: draftsOf(spec.inputs, simulation.inputs),
      opened: Date.now(),
    });
    return true;
  };
  // Flex below xl: the assistant's button sticks within the whole column, not a grid row of its own.
  return (
    <div className="flex flex-col gap-6 xl:grid xl:grid-cols-[minmax(0,1fr)_380px] xl:items-start">
      <div className="motion-stagger flex flex-col gap-6">
        <PageHeader band title={t("title")} description={t("intro")} />
        {!types ? (
          catalog.isError ? (
            <p role="alert">{tErrors(errorKey(catalog.error))}</p>
          ) : (
            <PageSkeleton label={t("loading")} />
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
            <section aria-labelledby={pickId} className="max-w-3xl">
              <Card>
                <CardHead
                  icon={Sparkles}
                  title={t("pickTitle")}
                  titleId={pickId}
                  className="items-center"
                />
                <CardContent>
                  <ul className="grid gap-3 sm:grid-cols-2">
                    {types.map((entry) => (
                      <TypeButton
                        key={entry.code}
                        type={entry.code}
                        available={entry.spec !== null}
                        pressed={
                          view.kind === "form" && view.type === entry.code
                        }
                        // The open type again keeps its form, taken answers included.
                        onPick={() =>
                          setView((current) =>
                            current.kind === "form" &&
                            current.type === entry.code
                              ? current
                              : { kind: "form", type: entry.code },
                          )
                        }
                      />
                    ))}
                  </ul>
                </CardContent>
              </Card>
            </section>
            {view.kind === "form" &&
              (() => {
                const spec = types.find((e) => e.code === view.type)?.spec;
                if (!spec) return null;
                // A failed refetch keeps the data: an open form stays, the error shows only
                // when there is no `today` at all.
                if (!me.data && me.isError)
                  return <p role="alert">{tErrors(errorKey(me.error))}</p>;
                if (file.isLoading || !me.data)
                  return <p role="status">{t("loading")}</p>;
                return (
                  <ScenarioForm
                    key={`${view.type}-${view.opened ?? ""}`}
                    type={view.type}
                    spec={spec}
                    facts={file.data?.facts ?? []}
                    today={me.data.today}
                    taken={view.taken}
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
              <SavedList
                scenarios={scenarios.data.scenarios}
                onOpen={(id) =>
                  setView({ kind: "saved", id, justSaved: false })
                }
              />
            )
          ) : scenarios.isError ? (
            <p role="alert">{tErrors(errorKey(scenarios.error))}</p>
          ) : null)}
      </div>
      <ChatPanel agent="what_if" onOpenForm={openInForm} />
    </div>
  );
}

/** A scenario type as a card to pick; one without a spec yet says it is coming. */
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
        // A button can't be `Card` (a div), so it takes `Card`'s surface classes; keep them alike.
        // The picked type is the one card that leads, as `Card`'s `highlighted`.
        data-highlighted={pressed || undefined}
        className={cn(
          "flex h-full w-full items-start gap-3 rounded-2xl border px-4 py-3 text-left shadow-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-60",
          pressed ? "border-brand bg-brand-subtle" : "border-border bg-card",
          available && "motion-lift lift-brand",
        )}
      >
        <IconTile icon={SCENARIO_ICON[type]} size="sm" />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex w-full items-start justify-between gap-3">
            <span className="font-medium">{t(`type.${type}.title`)}</span>
            {!available && <StatusChip tone="neutral">{t("soon")}</StatusChip>}
          </span>
          <span className="text-sm text-secondary-foreground">
            {t(`type.${type}.body`)}
          </span>
        </span>
      </button>
    </li>
  );
}

/** The saved scenarios as a grid of cards, each opening its scenario. */
function SavedList({
  scenarios,
  onOpen,
}: {
  scenarios: S["ScenarioItem"][];
  onOpen: (id: string) => void;
}) {
  const t = useTranslations("whatIf");
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex max-w-3xl flex-col gap-3">
      <h2 id={id} className="type-section">
        {t("savedTitle")}
      </h2>
      <ul className="grid gap-4 sm:grid-cols-2">
        {scenarios.map((scenario) => (
          <SavedItem
            key={scenario.id}
            scenario={scenario}
            onOpen={() => onOpen(scenario.id)}
          />
        ))}
      </ul>
    </section>
  );
}

/**
 * One saved scenario: its type, its status, when it was calculated and its total, signed as the
 * result's headline shows it; the whole card opens it.
 */
function SavedItem({
  scenario,
  onOpen,
}: {
  scenario: S["ScenarioItem"];
  onOpen: () => void;
}) {
  const t = useTranslations("whatIf");
  const signed = useSigned();
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        // `Card interactive`'s classes on a button, as TypeButton's.
        className="motion-lift lift-brand flex h-full w-full flex-col gap-3 rounded-2xl border border-border bg-card p-card text-left text-card-foreground shadow-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <span className="flex w-full items-start gap-3">
          <IconTile icon={SCENARIO_ICON[scenario.type]} size="sm" />
          <span className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="flex flex-wrap items-center justify-between gap-2">
              <span className="type-item">
                {t(`type.${scenario.type}.title`)}
              </span>
              <StatusChip
                tone={scenario.status === "confirmed" ? "success" : "neutral"}
              >
                {t(`status.${scenario.status}`)}
              </StatusChip>
            </span>
            <span className="text-sm text-muted-foreground">
              {t.rich("saved.computed", {
                when: () => <Timestamp value={scenario.computed_at} />,
              })}
            </span>
          </span>
        </span>
        {scenario.total_difference && (
          <span className="flex w-full flex-col gap-1 border-t border-border pt-3">
            <span className="text-sm text-muted-foreground">
              {t("saved.totalLabel")}
            </span>
            <span className="type-section">
              {signed(scenario.total_difference.value)}
            </span>
          </span>
        )}
      </button>
    </li>
  );
}
