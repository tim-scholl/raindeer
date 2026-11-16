"use client";

import { useQuery } from "@tanstack/react-query";
import { Calculator } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId } from "react";

import { useWhatIfLabels } from "@/app/(app)/what-if/labels";
import { ResultView } from "@/app/(app)/what-if/result";
import { Entered, useChangeText } from "@/app/(app)/what-if/saved";
import { Button } from "@/components/ui/button";
import { IconTile } from "@/components/ui/icon-tile";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";

import { useChatActions } from "./actions";
import { Reveal } from "./reveal";

type S = components["schemas"];
type Simulation = S["CatalogSimulationView"] | S["ChangesSimulationView"];

/**
 * A simulation in the assistant's answer (ADR-0033): what was taken from the question, and the
 * engine's result as the page shows it, months and traces, behind a button. A catalog type's
 * opens in its form; a free-form one can't be saved (D7).
 */
export function SimulationCard({ simulation }: { simulation: Simulation }) {
  const t = useTranslations("chat.whatIf.simulation");
  const tWhatIf = useTranslations("whatIf");
  const heading = useId();
  const { openInForm } = useChatActions();
  // The page's own query (same key): the spec words the result's "what changes" items.
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
    enabled: simulation.kind === "catalog",
  });
  const spec =
    simulation.kind === "catalog"
      ? catalog.data?.scenario_types.find((e) => e.code === simulation.type)
          ?.spec
      : null;
  return (
    <div
      role="group"
      aria-labelledby={heading}
      className="flex min-w-0 flex-col gap-3 rounded-2xl border border-border bg-card p-3 text-card-foreground"
    >
      <div className="flex items-center gap-3">
        <IconTile icon={Calculator} size="sm" />
        <h3 id={heading} className="type-item min-w-0">
          {simulation.kind === "catalog"
            ? tWhatIf(`type.${simulation.type}.title`)
            : t("freeForm")}
        </h3>
      </div>
      {simulation.kind === "catalog" ? (
        <Entered
          inputs={simulation.inputs}
          spec={spec}
          title={t("understood")}
        />
      ) : (
        simulation.result && <Changed changes={simulation.result.changes} />
      )}
      {simulation.result ? (
        <Reveal label={t("show")}>
          <ResultView result={simulation.result} spec={spec} embedded />
        </Reveal>
      ) : (
        <p>{tWhatIf("saved.noResult")}</p>
      )}
      {simulation.kind === "catalog" ? (
        openInForm && (
          <div className="flex flex-col items-start gap-1.5">
            <Button variant="outline" onClick={() => openInForm(simulation)}>
              {t("openForm")}
            </Button>
            <p className="text-sm text-muted-foreground">{t("openFormHint")}</p>
          </div>
        )
      ) : (
        <p className="text-sm text-muted-foreground">{t("notSaved")}</p>
      )}
    </div>
  );
}

/** The free-form changes the engine ran, as the confirmation words them. */
function Changed({ changes }: { changes: S["ScenarioChangeView"][] }) {
  const t = useTranslations("chat.whatIf.simulation");
  const labels = useWhatIfLabels();
  const change = useChangeText();
  return (
    <div className="flex flex-col gap-1">
      <h3 className="type-item">{t("changed")}</h3>
      <ul>
        {changes.map((c) => (
          <li
            key={`${c.fact_key}-${c.first_month}-${c.mode}`}
            className="flex flex-col gap-0.5 border-t border-border py-2 text-[15px]"
          >
            <span>
              <span className="font-medium">{labels.fact(c.fact_key)}</span>:{" "}
              {change.value(c)}
            </span>
            <span className="text-sm text-muted-foreground">
              {change.timing(c)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
