"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  Calculator,
  FileText,
  Globe,
  HandCoins,
  Lightbulb,
  ListChecks,
  Scale,
  SlidersHorizontal,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import { useLocale, useMessages, useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactElement, ReactNode } from "react";

import { MUNICIPALITY, municipalities } from "@/app/(app)/onboarding/questions";
import { useLabel } from "@/app/(app)/your-file/values";
import { FindingCard } from "@/components/objects/finding-card";
import { useValueFormat } from "@/components/objects/format";
import { Amount } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import { useFactValue } from "@/components/review/labels";
import { useTraceLabels } from "@/components/trace/labels";
import { ExternalSource } from "@/components/trace/trace";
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
import { cn } from "@/lib/utils";

type S = components["schemas"];
export type LineageNode = S["LineageNode"];
type NodeOf<K extends LineageNode["kind"]> = Extract<LineageNode, { kind: K }>;
type FactValue = S["FactNode"]["value"];

const linkClass =
  "w-fit text-left font-medium text-primary underline underline-offset-2";

// Narrows an API string to a message key; typed messages refuse a plain string.
const isKey = <K extends string>(
  labels: Record<K, string>,
  key: string,
): key is K => Object.hasOwn(labels, key);

/** Each kind's icon, beside its eyebrow. */
const NODE_ICON: Record<LineageNode["kind"], LucideIcon> = {
  source: FileText,
  fact: ListChecks,
  decision: Scale,
  parameter: SlidersHorizontal,
  section: BookOpen,
  external_source: Globe,
  step: Calculator,
  amount: HandCoins,
  reproduction: Scale,
  finding: Lightbulb,
};

/** A node's icon; a source that isn't a document is the user's own answer or correction. */
export const nodeIcon = (node: LineageNode): LucideIcon =>
  node.kind === "source" && node.object.type !== "document"
    ? UserRound
    : NODE_ICON[node.kind];

/** "7a" is section 7 a, as the trace writes it. */
const sectionKey = (key: string) => key.replace(/^(\d+)([a-z])$/i, "$1 $2");

/** A fact's value as text: a municipality by its name, anything else as documents show it. */
export function useFactText() {
  const locale = useLocale();
  const asInDocuments = useFactValue();
  return (key: string) =>
    (value: FactValue): string => {
      if (value.type === "code" && key === MUNICIPALITY) {
        const found = municipalities.find((m) => m.code === value.value);
        if (found) return locale === "sv" ? found.sv : found.fi;
      }
      return asInDocuments({ value, unit: null });
    };
}

/** What a node is called, in its heading and in the "from" and "used by" lines of others. */
export function useNodeName(benefit: S["BenefitCode"]) {
  const t = useTranslations("benefits.lineage");
  const tTrace = useTranslations("benefits.trace");
  const tObjects = useTranslations("objects");
  const tDecision = useTranslations("decision");
  const tProvenance = useTranslations("provenance");
  const labels = useTraceLabels();
  const factLabel = useLabel();
  return (node: LineageNode): string => {
    switch (node.kind) {
      case "source":
        return node.document_type
          ? tObjects(`documentType.${node.document_type}`)
          : t(`source.${node.source}`);
      case "fact":
        return factLabel(node.key);
      case "decision":
        return node.decision.benefit
          ? tDecision("title", {
              benefit: tObjects(`benefit.${node.decision.benefit}`),
            })
          : tDecision("unknownBenefit");
      case "parameter":
        return labels.parameter(node.name);
      case "section":
        return node.statute_id && node.section_key
          ? tTrace("rule.section", {
              statute: node.statute_id,
              section: sectionKey(node.section_key),
            })
          : (node.label ?? t("kind.section"));
      case "external_source":
        return node.title;
      case "step":
        return labels.step(node.code);
      case "amount":
        return t("kind.amount");
      case "reproduction":
        return t("kind.reproduction");
      case "finding":
        return node.finding_kind === "calculation_differs"
          ? tObjects("finding.calculation_differs.title", {
              benefit: tObjects(`benefit.${benefit}`),
            })
          : tProvenance("objectType.finding");
    }
  };
}

/** The short line above a node's name: its kind, and its status where it has one. */
export function useNodeEyebrow() {
  const t = useTranslations("benefits.lineage");
  const tObjects = useTranslations("objects");
  const tProvenance = useTranslations("provenance");
  const statuses = useMessages().provenance.status;
  const status = (value: string) =>
    isKey(statuses, value) ? tProvenance(`status.${value}`) : undefined;
  return (node: LineageNode): string => {
    const join = (kind: string, state?: string) =>
      state ? `${kind} · ${state}` : kind;
    switch (node.kind) {
      case "source":
        return node.object.type === "document"
          ? t("kind.document")
          : t("kind.source");
      case "fact":
        return join(t("kind.fact"), status(node.status));
      case "decision":
        return join(t("kind.decision"), status(node.decision.status));
      case "step":
        return t("kind.step", { position: node.position });
      case "amount":
        return join(t("kind.amount"), tObjects(`benefitStatus.${node.status}`));
      case "finding":
        return join(t("kind.finding"), status(node.status));
      default:
        return t(`kind.${node.kind}`);
    }
  };
}

/** An event as the provenance drawer words it: what was done, by whom, when. */
function useEventText() {
  const t = useTranslations("provenance");
  const commands = useMessages().provenance.command;
  const format = useValueFormat();
  return (event: S["ProvenanceEvent"]) =>
    t("event", {
      command: isKey(commands, event.command)
        ? t(`command.${event.command}`)
        : t("command.other"),
      actor: t(`actor.${event.actor_kind}`),
      date: format.timestamp(event.created_at),
    });
}

function Muted({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted-foreground">{children}</p>;
}

function Open({ children }: { children: ReactElement }) {
  return <div className="pt-1">{children}</div>;
}

/**
 * What a node shows under its name and what it opens: a document or decision its page, a fact
 * its provenance drawer, a section or a rule value the section sheet, the finding its card.
 * `month` is the day the trace reads the law for; `estimated` marks an amount that is the
 * decision's, with the rules' figure beside it.
 */
export function NodeBody({
  node,
  view,
  estimated,
}: {
  node: LineageNode;
  view: S["LineageView"];
  estimated: boolean;
}) {
  switch (node.kind) {
    case "source":
      return <SourceBody node={node} />;
    case "fact":
      return <FactBody node={node} />;
    case "decision":
      return <DecisionBody node={node} />;
    case "parameter":
      return <ParameterBody node={node} month={view.month} />;
    case "section":
      return <SectionBody node={node} month={view.month} />;
    case "external_source":
      return <ExternalBody node={node} />;
    case "step":
      return <StepBody node={node} />;
    case "amount":
      return <AmountBody node={node} estimated={estimated} />;
    case "reproduction":
      return <ReproductionBody node={node} benefit={view.benefit_code} />;
    case "finding":
      return <FindingBody node={node} />;
  }
}

function SourceBody({ node }: { node: NodeOf<"source"> }) {
  const tProvenance = useTranslations("provenance");
  const event = useEventText();
  return (
    <>
      {node.event && <Muted>{event(node.event)}</Muted>}
      <Open>
        {node.object.type === "document" ? (
          <Link href={`/documents/${node.object.id}`} className={linkClass}>
            {tProvenance("sourceObject.document")}
          </Link>
        ) : (
          // An answer or a correction has no page: the fact's drawer tells where it came from.
          <ProvenanceDrawer of={node.object}>
            <button type="button" className={linkClass}>
              {tProvenance("showOrigin")}
            </button>
          </ProvenanceDrawer>
        )}
      </Open>
    </>
  );
}

function FactBody({ node }: { node: NodeOf<"fact"> }) {
  const t = useTranslations("benefits.lineage");
  const tProvenance = useTranslations("provenance");
  const format = useValueFormat();
  const event = useEventText();
  const text = useFactText()(node.key);
  return (
    <>
      <p className="font-medium tabular-nums">{text(node.value)}</p>
      {node.valid_from && (
        <Muted>
          {t("period", {
            period: format.period({
              start: node.valid_from,
              end: node.valid_to,
            }),
          })}
        </Muted>
      )}
      <Muted>{event(node.confirmed_by ?? node.origin)}</Muted>
      <Open>
        <ProvenanceDrawer of={node.object} value={text}>
          <button type="button" className={linkClass}>
            {tProvenance("showOrigin")}
          </button>
        </ProvenanceDrawer>
      </Open>
    </>
  );
}

function DecisionBody({ node }: { node: NodeOf<"decision"> }) {
  const tBenefits = useTranslations("benefits");
  const tProvenance = useTranslations("provenance");
  const format = useValueFormat();
  const event = useEventText();
  const date = node.decision.decision_date;
  return (
    <>
      {date && (
        <p>
          {tBenefits.rich("decisionOf", {
            date: () => format.date(date.value),
          })}
        </p>
      )}
      <Muted>{event(node.confirmed_by ?? node.origin)}</Muted>
      <Open>
        <Link href={`/decisions/${node.object.id}`} className={linkClass}>
          {tProvenance("sourceObject.decision")}
        </Link>
      </Open>
    </>
  );
}

function LawText({ id, month }: { id: string; month: string | null }) {
  const tTrace = useTranslations("benefits.trace");
  return (
    <SectionVersionSheet id={id} asOf={month ?? undefined}>
      <button type="button" className={linkClass}>
        {tTrace("lawText")}
      </button>
    </SectionVersionSheet>
  );
}

function ParameterBody({
  node,
  month,
}: {
  node: NodeOf<"parameter">;
  month: string | null;
}) {
  const tTrace = useTranslations("benefits.trace");
  const labels = useTraceLabels();
  const format = useValueFormat();
  return (
    <>
      <p className="font-medium tabular-nums">
        {labels.parameterValue(node.value, node.unit)}
      </p>
      <Muted>
        {tTrace("validFrom", { date: format.date(node.valid_from) })}
      </Muted>
      {node.assumed_unchanged && <Muted>{tTrace("assumedUnchanged")}</Muted>}
      <Open>
        {node.source.kind === "corpus" ? (
          <LawText id={node.source.section_version_id} month={month} />
        ) : (
          <ExternalSource source={node.source} />
        )}
      </Open>
    </>
  );
}

function SectionBody({
  node,
  month,
}: {
  node: NodeOf<"section">;
  month: string | null;
}) {
  // A section the corpus holds no wording of is named only, as in the trace.
  if (node.section_version_id === null) return null;
  return (
    <Open>
      <LawText id={node.section_version_id} month={month} />
    </Open>
  );
}

function ExternalBody({ node }: { node: NodeOf<"external_source"> }) {
  const tTrace = useTranslations("benefits.trace");
  const format = useValueFormat();
  return (
    <Muted>
      {tTrace("published", { date: format.date(node.published) })},{" "}
      {tTrace("readOn", { date: format.date(node.read_on) })}
    </Muted>
  );
}

/**
 * A node's name; an outside source's is the link to it, since that is what it opens. Only web
 * links: the URL is a stored value, and a `javascript:` one must never become a link.
 */
export function NodeName({ node, name }: { node: LineageNode; name: string }) {
  if (node.kind !== "external_source") return name;
  const href = node.page_url ?? node.url;
  if (!/^https?:\/\//i.test(href)) return name;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(linkClass, "break-words")}
    >
      {name}
    </a>
  );
}

function StepBody({ node }: { node: NodeOf<"step"> }) {
  const tTrace = useTranslations("benefits.trace");
  const labels = useTraceLabels();
  // What a code value is called follows the step: `municipality_group` for its result.
  const resultName = node.code.split(".").at(-1) ?? node.code;
  return (
    <>
      {node.inputs.length > 0 && (
        <dl className="flex flex-col gap-1 text-xs">
          {node.inputs.map((input) => (
            <div
              key={input.name}
              className="flex flex-wrap justify-between gap-x-2"
            >
              <dt className="text-muted-foreground">
                {labels.input(input.name)}
              </dt>
              <dd className="tabular-nums">
                {labels.figure(input.name, input.value.value)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <p className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 rounded-md bg-muted px-2 py-1 font-medium">
        <span>{tTrace("result")}</span>
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="tabular-nums">
            {labels.figure(resultName, node.result.value)}
          </span>
          <ProvenanceBadge kind={node.result.provenance} />
        </span>
      </p>
    </>
  );
}

function AmountBody({
  node,
  estimated,
}: {
  node: NodeOf<"amount">;
  estimated: boolean;
}) {
  const t = useTranslations("benefits.lineage");
  const format = useValueFormat();
  return (
    <>
      {node.amount_monthly ? (
        <p className="flex flex-wrap items-center gap-2">
          <span className="type-section">
            <Amount value={node.amount_monthly.value} unit="eur_per_month" />
          </span>
          <ProvenanceBadge
            kind={node.amount_monthly.provenance}
            of={node.object}
          />
        </p>
      ) : (
        <p>{t("noAmount")}</p>
      )}
      {node.period && (
        <Muted>
          {t("period", { period: format.period(node.period.value) })}
        </Muted>
      )}
      {estimated && <p className="text-xs">{t("amountDecided")}</p>}
      <Open>
        <Link
          href={`/benefits#benefit-${node.benefit_code}`}
          className={linkClass}
        >
          {t("openCard")}
        </Link>
      </Open>
    </>
  );
}

function ReproductionBody({
  node,
  benefit,
}: {
  node: NodeOf<"reproduction">;
  benefit: S["BenefitCode"];
}) {
  const t = useTranslations("benefits");
  const format = useValueFormat();
  const amount = (value: S["Money"]) =>
    node.per_day
      ? t("perDay", { amount: format.amount(value) })
      : format.amount(value, "eur_per_month");
  const ours = node.calculated_amount;
  const [tone, verdict]: [StatusTone, string] = !ours
    ? ["neutral", t("reproduction.chip.none")]
    : node.differs
      ? ["warning", t("reproduction.chip.differs")]
      : ["success", t("reproduction.chip.matches")];
  return (
    <>
      <span>
        <StatusChip tone={tone}>{verdict}</StatusChip>
      </span>
      <dl className="flex flex-col gap-1 text-xs">
        <Row label={t("reproduction.month")}>{format.month(node.month)}</Row>
        <Row label={t("reproduction.decisionSays")}>
          {amount(node.decision_amount.value)}
        </Row>
        <Row label={t("reproduction.ours")}>
          {ours ? amount(ours.value) : t("reproduction.notCalculated")}
        </Row>
      </dl>
      <Open>
        <Link href={`/benefits#benefit-${benefit}`} className={linkClass}>
          {t("lineage.openCard")}
        </Link>
      </Open>
    </>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="tabular-nums">{children}</dd>
    </div>
  );
}

function FindingBody({ node }: { node: NodeOf<"finding"> }) {
  const t = useTranslations("benefits.lineage");
  const tProvenance = useTranslations("provenance");
  return (
    <Open>
      <Sheet>
        <SheetTrigger asChild>
          <button type="button" className={linkClass}>
            {t("openFinding")}
          </button>
        </SheetTrigger>
        <SheetContent
          closeLabel={tProvenance("close")}
          aria-describedby={undefined}
          className="overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-md"
        >
          <SheetHeader className="pr-14">
            <SheetTitle>{tProvenance("objectType.finding")}</SheetTitle>
          </SheetHeader>
          {/* Mounted only while open, so Now's view loads on demand. */}
          <FindingFromNow id={node.object.id} />
        </SheetContent>
      </Sheet>
    </Open>
  );
}

/**
 * The finding's card from `GET /v1/now`, with its own actions (as a chat's object card shows
 * it); the lineage lists only open findings, but one handled meanwhile is said to be gone.
 */
function FindingFromNow({ id }: { id: string }) {
  const t = useTranslations("benefits.lineage");
  const tProvenance = useTranslations("provenance");
  const now = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  if (now.isError)
    return (
      <p role="alert" className="px-4">
        {tProvenance("error")}
      </p>
    );
  if (!now.data)
    return (
      <p role="status" className="px-4">
        {tProvenance("loading")}
      </p>
    );
  const item = now.data.findings.find((finding) => finding.id === id);
  return (
    <div className="px-4 pb-6">
      {item ? <FindingCard finding={item} /> : <p>{t("notOnNow")}</p>}
    </div>
  );
}
