"use client";

import { useTranslations } from "next-intl";
import { Fragment, useId, type KeyboardEvent, type ReactNode } from "react";

import {
  OriginIcon,
  OriginLegend,
  origin,
  underline,
} from "@/components/provenance/origin";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import {
  numberSources,
  originsOf,
  spacedParts,
  type Source,
} from "./claim-sources";
import { useValueFormat } from "./format";

type S = components["schemas"];

const focusRing =
  "rounded-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50";
const markClass = cn(
  focusRing,
  "inline-block min-w-[1.4em] px-0.5 text-center text-[0.72em] leading-none font-semibold text-primary hover:bg-accent",
);
const sourceButton = cn(
  focusRing,
  "text-start font-medium text-primary underline-offset-2 hover:underline",
);

/**
 * Verified claims (ADR-0024): the model's text runs as written, each value slot formatted from
 * its resolved value and underlined by its origin (ADR-0031), opening that origin when the slot
 * names its object; after each sentence the numbers of its sources, listed once at the foot with
 * a legend of the origins. `lead` is a sentence set larger before the others (the explanation's
 * headline); `legend={false}` leaves the legend out, and `shared` the whole foot to the card
 * around several of these.
 * Shared by the explanation (8.9), drafted fields (8.10) and chat answers (8.13).
 */
export function Claims({
  claims,
  lead,
  legend = true,
  shared,
}: {
  claims: S["ClaimView"][];
  lead?: S["ClaimView"];
  legend?: boolean;
  /** A card's numbering of the sources of several `Claims`; the card shows the one foot. */
  shared?: SharedSources;
}) {
  const id = useId();
  const all = lead ? [lead, ...claims] : claims;
  const { sources, marks } = numberSources(all, shared?.sources);
  const sourceId = sourceIdOf(shared?.id ?? id);
  return (
    <div className="flex flex-col gap-3">
      {all.map((claim, index) => (
        <Sentence
          key={index}
          claim={claim}
          lead={!!lead && index === 0}
          marks={marks[index]}
          sources={sources}
          sourceId={sourceId}
        />
      ))}
      {!shared && (
        <ClaimsFoot
          id={id}
          sources={sources}
          origins={legend ? originsOf(all) : []}
        />
      )}
    </div>
  );
}

export type SharedSources = { id: string; sources: Source[] };

const sourceIdOf = (id: string) => (number: number) => `${id}-source-${number}`;

/**
 * The foot of a card of claims: its sources, numbered as the marks are, then the legend. A card
 * with several `Claims` numbers them with `numberSources` and passes `shared` to each.
 */
export function ClaimsFoot({
  id,
  sources,
  origins,
}: {
  id: string;
  sources: Source[];
  origins: S["ProvenanceKind"][];
}) {
  const t = useTranslations("provenance");
  const sourceId = sourceIdOf(id);
  if (sources.length === 0 && origins.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      {sources.length > 0 && (
        <div className="flex flex-col gap-1">
          <span
            id={`${id}-sources`}
            className="type-eyebrow text-muted-foreground"
          >
            {t("sources")}
          </span>
          <ol
            aria-labelledby={`${id}-sources`}
            className="type-small flex list-decimal flex-col gap-1 ps-5 marker:text-muted-foreground"
          >
            {sources.map((source, index) => (
              <li
                key={index}
                id={sourceId(index + 1)}
                // A catalog source's mark links here; its focus lands on the entry.
                tabIndex={source.type === "catalog" ? -1 : undefined}
                className={cn("ps-1", focusRing)}
              >
                <SourceEntry source={source} />
              </li>
            ))}
          </ol>
        </div>
      )}
      <OriginLegend origins={origins} />
    </div>
  );
}

function Sentence({
  claim,
  lead,
  marks,
  sources,
  sourceId,
}: {
  claim: S["ClaimView"];
  lead: boolean;
  marks: number[];
  sources: Source[];
  sourceId: (number: number) => string;
}) {
  const sup = marks.length > 0 && (
    <sup className="ms-0.5 inline-flex gap-0.5">
      {marks.map((number) => (
        <Mark
          key={number}
          number={number}
          source={sources[number - 1]}
          href={`#${sourceId(number)}`}
        />
      ))}
    </sup>
  );
  const spaced = spacedParts(claim.parts);
  const parts = spaced.map((part, index) => {
    const last = index === spaced.length - 1;
    if (part.type === "slot") {
      const value = <Value key={index} part={part} />;
      // The marks stay on the line of the sentence's last word or value.
      return last && sup ? (
        <span key={index} className="whitespace-nowrap">
          {value}
          {sup}
        </span>
      ) : (
        value
      );
    }
    if (!last || !sup) return <Fragment key={index}>{part.text}</Fragment>;
    const [, head, tail] = part.text.match(/^([\s\S]*\s)?(\S*)$/) ?? [];
    return (
      <Fragment key={index}>
        {head}
        <span className="whitespace-nowrap">
          {tail}
          {sup}
        </span>
      </Fragment>
    );
  });
  return (
    <p
      className={cn(
        // The headline reads as a sentence, at the section's size but not its weight.
        lead ? "type-section font-medium" : "leading-relaxed",
      )}
    >
      {parts}
      {claim.parts.length === 0 && sup}
    </p>
  );
}

/** The object a slot reads (ADR-0024: `decision.*` and `deadline.*`, `ref` its id), if any. */
function slotObject(part: S["ResolvedSlot"]): S["ObjectRef"] | null {
  const [type] = part.slot.split(".");
  return part.ref && (type === "decision" || type === "deadline")
    ? { type, id: part.ref }
    : null;
}

// A button that wraps like text: a period breaks between its dates, which a <button> (always an
// inline block) can't.
function onKeys(event: KeyboardEvent<HTMLElement>) {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    event.currentTarget.click();
  }
}

function Value({ part }: { part: S["ResolvedSlot"] }) {
  const t = useTranslations("provenance");
  const format = useValueFormat();
  const text = format.slotInText(part.value, part.unit);
  const name = t("inText", { origin: t(`kind.${part.provenance}`) });
  const of = slotObject(part);
  const className = cn(
    "font-semibold whitespace-nowrap",
    underline,
    origin[part.provenance].line,
  );
  // A period is wider than a 360 px card: it breaks between its dates. Only up to its last word,
  // which stays with the icon and any marks after it; Chrome would break at the end of a
  // wrapping span even inside a `nowrap` one (found in the 10.5 screenshots).
  const [, head, tail] =
    part.value.type === "period"
      ? (text.match(/^([\s\S]*\s)?(\S*)$/) ?? [])
      : [];
  const content: ReactNode = (
    <>
      {head ? (
        <>
          <span className="whitespace-normal">{head}</span>
          {tail}
        </>
      ) : (
        text
      )}
      <OriginIcon kind={part.provenance} />
    </>
  );
  if (!of)
    return (
      <span data-origin={part.provenance} className={className}>
        {content}
        <span className="sr-only"> {name}</span>
      </span>
    );
  return (
    <ProvenanceDrawer of={of}>
      <span
        role="button"
        tabIndex={0}
        aria-label={`${text} ${name}`}
        data-origin={part.provenance}
        onKeyDown={onKeys}
        className={cn(className, focusRing, "cursor-pointer hover:bg-accent")}
      >
        {content}
      </span>
    </ProvenanceDrawer>
  );
}

/** The referral code of a `referral.<code>` entry; "other" for any other entry. */
function referralCode(entry: string): string {
  const [kind, code, ...rest] = entry.split(".");
  return kind === "referral" && code && rest.length === 0 ? code : "other";
}

function useSourceLabel() {
  const t = useTranslations("provenance");
  return (source: Source) => {
    switch (source.type) {
      case "section_version":
        return `${source.statute_id} ${source.label}`;
      case "object":
        return t(`objectType.${source.object.type}`);
      case "catalog":
        // The API serves the entry's key only (`referral.legal_aid`): a referral is labelled
        // with its organisation from i18n, any other entry as the guide.
        return t("catalog", { code: referralCode(source.entry) });
      case "calculation":
        // A What if answer's simulation or estimate (ADR-0033), named by its origin.
        return t(
          source.result === "estimate" ? "kind.ai_estimate" : "kind.calculated",
        );
    }
  };
}

/** A sentence's mark: it opens its source as the foot's entry does; a catalog entry it links to. */
function Mark({
  number,
  source,
  href,
}: {
  number: number;
  source: Source;
  href: string;
}) {
  const t = useTranslations("provenance");
  const label = t("sourceMark", { number, source: useSourceLabel()(source) });
  const button = (
    <button type="button" aria-label={label} className={markClass}>
      {number}
    </button>
  );
  switch (source.type) {
    case "section_version":
      return (
        <SectionVersionSheet id={source.section_version_id} asOf={source.as_of}>
          {button}
        </SectionVersionSheet>
      );
    case "object":
      return <ProvenanceDrawer of={source.object}>{button}</ProvenanceDrawer>;
    case "catalog":
      return (
        <a href={href} aria-label={label} className={markClass}>
          {number}
        </a>
      );
    case "calculation":
      return (
        <span aria-label={label} className={markClass}>
          {number}
        </span>
      );
  }
}

function SourceEntry({ source }: { source: Source }) {
  const label = useSourceLabel()(source);
  switch (source.type) {
    case "section_version":
      return (
        <>
          <SectionVersionSheet
            id={source.section_version_id}
            asOf={source.as_of}
          >
            <button type="button" className={sourceButton}>
              {label}
            </button>
          </SectionVersionSheet>
          {source.heading && (
            <span className="text-muted-foreground"> · {source.heading}</span>
          )}
        </>
      );
    case "object":
      return (
        <ProvenanceDrawer of={source.object}>
          <button type="button" className={sourceButton}>
            {label}
          </button>
        </ProvenanceDrawer>
      );
    case "catalog":
    case "calculation":
      return <span>{label}</span>;
  }
}
