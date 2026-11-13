"use client";

import { useQuery } from "@tanstack/react-query";
import { Route } from "lucide-react";
import { useMessages, useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactElement } from "react";

import { useValueFormat } from "@/components/objects/format";
import { IconTile } from "@/components/ui/icon-tile";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { OBJECT_ICON } from "./object-icon";

type S = components["schemas"];
/** A fact's value as its screen shows it, label and unit included. */
export type FactValueText = (
  value: NonNullable<S["ProvenanceStep"]["value"]>,
) => string;

// Narrows an API string to a message key; typed messages refuse `t.has` with a plain string.
const isKey = <K extends string>(
  labels: Record<K, string>,
  key: string,
): key is K => Object.hasOwn(labels, key);

// The pages of 8.7 and 8.9.
const sourceHref = { document: "/documents", decision: "/decisions" } as const;

/** `children` opens a side sheet with `of`'s origin chain (`GET /v1/provenance/…`). */
export function ProvenanceDrawer({
  of,
  value,
  children,
}: {
  of: S["ObjectRef"];
  value?: FactValueText;
  children: ReactElement;
}) {
  const t = useTranslations("provenance");
  return (
    <Sheet>
      <SheetTrigger asChild>{children}</SheetTrigger>
      <SheetContent
        closeLabel={t("close")}
        className="overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-md"
      >
        <SheetHeader className="flex-row items-start gap-3 pr-14">
          <IconTile icon={Route} />
          <div className="flex min-w-0 flex-col gap-0.5">
            <SheetTitle>{t("title")}</SheetTitle>
            <SheetDescription>{t("description")}</SheetDescription>
          </div>
        </SheetHeader>
        {/* The sheet mounts its content only while open, so the chain loads on demand. */}
        <Chain of={of} value={value} />
      </SheetContent>
    </Sheet>
  );
}

function Chain({ of, value }: { of: S["ObjectRef"]; value?: FactValueText }) {
  const t = useTranslations("provenance");
  const { data, isError } = useQuery({
    queryKey: ["provenance", of.type, of.id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/provenance/{object_type}/{object_id}", {
          params: { path: { object_type: of.type, object_id: of.id } },
        }),
      ),
  });
  if (isError)
    return (
      <p role="alert" className="px-4">
        {t("error")}
      </p>
    );
  if (!data)
    return (
      <p role="status" className="px-4">
        {t("loading")}
      </p>
    );
  return (
    <ol className="motion-stagger flex flex-col px-4 pb-6">
      {data.chain.map((step, index) => (
        <Step
          key={step.id}
          step={step}
          earlier={index > 0}
          last={index === data.chain.length - 1}
          value={value}
        />
      ))}
    </ol>
  );
}

/** One object of the chain: its icon on the line that joins it to the step it came from. */
function Step({
  step,
  earlier,
  last,
  value,
}: {
  step: S["ProvenanceStep"];
  earlier: boolean;
  last: boolean;
  value?: FactValueText;
}) {
  const t = useTranslations("provenance");
  const labels = useMessages().provenance;
  const source = step.source_object;
  // The origin is normally in the history too; older rows have no history (provenance.py).
  const events = [
    step.origin,
    ...step.history.filter((e) => e.event_id !== step.origin.event_id),
  ];
  return (
    <li className={cn("relative flex gap-3", !last && "pb-6")}>
      {!last && (
        <span
          aria-hidden
          className="absolute start-5 top-11 bottom-1 w-0.5 -translate-x-1/2 rounded-full bg-border"
        />
      )}
      <IconTile
        icon={OBJECT_ICON[step.type]}
        tone={earlier ? "neutral" : "brand"}
      />
      <div className="flex min-w-0 flex-col gap-1.5 pt-2">
        {earlier && (
          <p className="text-xs text-muted-foreground">{t("earlier")}</p>
        )}
        <p className="font-semibold">
          {t(`objectType.${step.type}`)}
          {isKey(labels.status, step.status) && (
            <span className="font-normal text-muted-foreground">
              {" · "}
              {t(`status.${step.status}`)}
            </span>
          )}
        </p>
        {value && step.value && (
          <p>{t("value", { value: value(step.value) })}</p>
        )}
        {step.source && <p>{t(`source.${step.source}`)}</p>}
        {source && isKey(sourceHref, source.type) && (
          <Link
            href={`${sourceHref[source.type]}/${source.id}`}
            className="w-fit"
          >
            {t(`sourceObject.${source.type}`)}
          </Link>
        )}
        {step.rule && <Rule rule={step.rule} />}
        <ul className="flex flex-col gap-0.5 text-sm text-muted-foreground">
          {events.map((event) => (
            <li key={event.event_id}>
              <Event event={event} />
            </li>
          ))}
        </ul>
      </div>
    </li>
  );
}

/**
 * The rule that computed the step, by its name; a rule the texts don't name yet (one added to
 * the deadline table later) shows its id, so the step can still be traced.
 */
function Rule({ rule }: { rule: S["DeadlineRule"] }) {
  const t = useTranslations("provenance");
  const names = useMessages().provenance.ruleName;
  // Ids are dotted paths ("appeal.kela.housing_allowance.appeal"); the texts key them flat.
  const key = rule.rule_id.replaceAll(".", "_");
  const name = isKey(names, key) ? t(`ruleName.${key}`) : rule.rule_id;
  return (
    <p>
      {rule.table_version
        ? t("ruleTable", { rule: name, version: rule.table_version })
        : t("rule", { rule: name })}
    </p>
  );
}

function Event({ event }: { event: S["ProvenanceEvent"] }) {
  const t = useTranslations("provenance");
  const labels = useMessages().provenance;
  const format = useValueFormat();
  return t("event", {
    command: isKey(labels.command, event.command)
      ? t(`command.${event.command}`)
      : t("command.other"),
    actor: t(`actor.${event.actor_kind}`),
    date: format.timestamp(event.created_at),
  });
}
