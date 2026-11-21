"use client";

import { useFormatter, useTranslations } from "next-intl";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
  type ReactNode,
  type RefObject,
} from "react";

import { IconTile } from "@/components/ui/icon-tile";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import {
  columnsOf,
  connectorPaths,
  neighbours,
  type Connector,
  type Link,
  type Rect,
} from "./graph";
import {
  NodeBody,
  NodeName,
  nodeIcon,
  useNodeEyebrow,
  useNodeName,
  type LineageNode,
} from "./node-card";

type S = components["schemas"];

// Tailwind's `md`: from here the columns stand side by side and the connectors are drawn.
const WIDE = "(min-width: 48rem)";

/** Whether the screen is `md` wide; false on the server, so the first render matches. */
function useColumnsLayout() {
  return useSyncExternalStore(
    (onChange) => {
      const query = window.matchMedia(WIDE);
      query.addEventListener("change", onChange);
      return () => query.removeEventListener("change", onChange);
    },
    () => window.matchMedia(WIDE).matches,
    () => false,
  );
}

/**
 * A benefit's amount and how we know it (13.3's lineage): the nodes in columns from the sources
 * to the amount and the decision check, the connectors drawn in SVG from the nodes' measured
 * boxes and hidden from screen readers. The reading order is a list per column, each node saying
 * in text what it comes from and what uses it; below `md` the columns stack and that text shows.
 */
export function LineageGraph({ view }: { view: S["LineageView"] }) {
  const t = useTranslations("benefits.lineage");
  const wide = useColumnsLayout();
  const columns = useMemo(() => columnsOf(view.nodes), [view.nodes]);
  const columnIndex = useMemo(
    () =>
      new Map(
        columns.flatMap((column, index) =>
          column.nodes.map((node) => [node.id, index] as const),
        ),
      ),
    [columns],
  );
  const links = useMemo(() => neighbours(view.edges), [view.edges]);
  const byId = useMemo(
    () => new Map(view.nodes.map((node) => [node.id, node])),
    [view.nodes],
  );
  const box = useRef<HTMLDivElement>(null);
  const connectors = useConnectors(box, wide, view.edges, columnIndex);
  // The node under the pointer or holding the focus: its connectors stand out.
  const [active, setActive] = useState<string | null>(null);
  const linked = (id: string) =>
    active !== null &&
    [
      ...(links.from.get(active) ?? []),
      ...(links.usedBy.get(active) ?? []),
    ].some((link) => link.id === id);

  return (
    <>
      <div
        role="region"
        aria-label={t("graph")}
        // Side by side, the columns scroll sideways when wider than the page: focusable to scroll
        // by keys. Stacked, nothing scrolls, so no extra tab stop.
        tabIndex={wide ? 0 : undefined}
        className="-mx-1 overflow-x-auto rounded-2xl px-1 pb-2 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        <div
          ref={box}
          data-layout={wide ? "columns" : "stacked"}
          style={{ "--columns": columns.length } as CSSProperties}
          className="relative grid gap-8 md:min-w-max md:grid-cols-[repeat(var(--columns),minmax(12rem,16rem))] md:gap-x-12"
        >
          {wide && (
            <svg
              data-connectors
              aria-hidden
              focusable="false"
              className="pointer-events-none absolute inset-0 size-full overflow-visible"
            >
              {connectors.map((c) => {
                const on =
                  active !== null && (c.from === active || c.to === active);
                return (
                  <g
                    key={c.key}
                    data-connector={c.key}
                    className={cn(
                      "transition-opacity duration-(--motion-base)",
                      on ? "text-primary" : "text-input",
                      active !== null && !on && "opacity-25",
                    )}
                  >
                    <path
                      d={c.d}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={on ? 2 : 1.25}
                      // The decision's amount isn't the trace's result, nor is a replaced value used.
                      strokeDasharray={
                        c.relation === "estimate_of" ||
                        c.relation === "replaced_by"
                          ? "5 4"
                          : undefined
                      }
                    />
                    <circle
                      cx={c.end.x}
                      cy={c.end.y}
                      r={on ? 3.5 : 2.5}
                      fill="currentColor"
                    />
                  </g>
                );
              })}
            </svg>
          )}
          {columns.map((column, index) => (
            <Column
              key={column.key}
              title={t(`columns.${column.key}`)}
              index={index}
            >
              {column.nodes.map((node) => (
                <NodeCard
                  key={node.id}
                  node={node}
                  view={view}
                  column={index}
                  from={links.from.get(node.id) ?? []}
                  usedBy={links.usedBy.get(node.id) ?? []}
                  byId={byId}
                  active={active === node.id}
                  linked={linked(node.id)}
                  onActive={setActive}
                />
              ))}
            </Column>
          ))}
        </div>
      </div>
      {view.assumptions.length > 0 && <Assumptions codes={view.assumptions} />}
    </>
  );
}

/**
 * The connectors between the nodes' boxes, measured after layout and again whenever the graph's
 * box or the window changes size. Without layout (jsdom) every box is empty and nothing is drawn.
 */
function useConnectors(
  box: RefObject<HTMLDivElement | null>,
  wide: boolean,
  edges: S["LineageEdge"][],
  columnIndex: Map<string, number>,
): Connector[] {
  const [connectors, setConnectors] = useState<Connector[]>([]);
  useEffect(() => {
    const element = box.current;
    if (!wide || !element) return;
    let frame = 0;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const origin = element.getBoundingClientRect();
        const rects = new Map<string, Rect>();
        for (const node of element.querySelectorAll<HTMLElement>(
          "[data-node]",
        )) {
          const rect = node.getBoundingClientRect();
          rects.set(node.dataset.node!, {
            x: rect.left - origin.left,
            y: rect.top - origin.top,
            width: rect.width,
            height: rect.height,
          });
        }
        setConnectors(connectorPaths(edges, rects, columnIndex));
      });
    };
    measure();
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(measure);
    observer?.observe(element);
    window.addEventListener("resize", measure);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [box, wide, edges, columnIndex]);
  return connectors;
}

function Column({
  title,
  index,
  children,
}: {
  title: string;
  index: number;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section
      aria-labelledby={heading}
      data-column={index}
      className="relative flex min-w-0 flex-col gap-3"
    >
      <h2 id={heading} className="type-eyebrow text-muted-foreground">
        {title}
      </h2>
      <ul className="flex flex-col gap-3">{children}</ul>
    </section>
  );
}

function NodeCard({
  node,
  view,
  column,
  from,
  usedBy,
  byId,
  active,
  linked,
  onActive,
}: {
  node: LineageNode;
  view: S["LineageView"];
  column: number;
  from: Link[];
  usedBy: Link[];
  byId: Map<string, LineageNode>;
  active: boolean;
  linked: boolean;
  onActive: (id: string | null) => void;
}) {
  const t = useTranslations("benefits.lineage");
  const formatter = useFormatter();
  const nameOf = useNodeName(view.benefit_code);
  const eyebrow = useNodeEyebrow();
  const heading = useId();
  const name = nameOf(node);
  // A relation that isn't plain feeding says so beside the other node's name.
  const describe = (links: Link[], side: "from" | "usedBy") =>
    formatter.list(
      links.flatMap(({ id, relation }) => {
        const other = byId.get(id);
        if (!other) return [];
        const otherName = nameOf(other);
        if (relation === "estimate_of")
          return [t("relation.compare", { name: otherName })];
        if (relation === "replaced_by")
          return [
            t(side === "from" ? "relation.earlier" : "relation.later", {
              name: otherName,
            }),
          ];
        return [otherName];
      }),
      { type: "conjunction" },
    );
  // Gated on the described text: a link to a node that isn't there describes nothing.
  const fromNames = describe(from, "from");
  const usedByNames = describe(usedBy, "usedBy");
  const estimated = from.some((link) => link.relation === "estimate_of");
  const lead = node.kind === "amount";
  const warn = node.kind === "finding";
  return (
    <li
      data-node={node.id}
      data-column={column}
      aria-labelledby={heading}
      onMouseEnter={() => onActive(node.id)}
      onMouseLeave={() => onActive(null)}
      onFocus={() => onActive(node.id)}
      onBlur={() => onActive(null)}
      className={cn(
        "relative flex flex-col gap-1.5 rounded-xl border p-3 text-sm shadow-xs transition-colors duration-(--motion-base)",
        lead ? "border-brand bg-brand-subtle" : "bg-card",
        active || linked ? "border-primary" : !lead && "border-border",
        active && "ring-2 ring-primary/30",
      )}
    >
      <div className="flex items-center gap-2">
        <IconTile
          icon={nodeIcon(node)}
          size="sm"
          tone={lead ? "brand" : warn ? "warning" : "neutral"}
        />
        <span className="type-eyebrow min-w-0 text-muted-foreground">
          {eyebrow(node)}
        </span>
      </div>
      <h3 id={heading} className="type-item break-words first-letter:uppercase">
        <NodeName node={node} name={name} />
      </h3>
      <NodeBody node={node} view={view} estimated={estimated} />
      {/* What the connectors show, in words: shown when the columns stack, read out always. */}
      {(fromNames || usedByNames) && (
        <div className="flex flex-col gap-0.5 border-t border-border pt-1.5 text-xs text-secondary-foreground md:sr-only">
          {fromNames && <p>{t("from", { names: fromNames })}</p>}
          {usedByNames && <p>{t("usedBy", { names: usedByNames })}</p>}
        </div>
      )}
    </li>
  );
}

function Assumptions({ codes }: { codes: S["Assumption"][] }) {
  const tTrace = useTranslations("benefits.trace");
  const heading = useId();
  return (
    <div className="flex max-w-prose flex-col gap-1.5 border-t border-border pt-4 text-sm">
      <p id={heading} className="font-medium">
        {tTrace("assumptions")}
      </p>
      <ul
        aria-labelledby={heading}
        className="list-disc pl-5 text-secondary-foreground"
      >
        {codes.map((code) => (
          <li key={code}>{tTrace(`assumption.${code}`)}</li>
        ))}
      </ul>
    </div>
  );
}
