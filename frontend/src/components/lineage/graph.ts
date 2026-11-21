// The lineage graph's layout as data: which column a node stands in, what feeds it and what it
// feeds, and the connectors between measured boxes. No I/O and no values: amounts and dates
// stay as the response gives them (R6).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Node = S["LineageNode"];
type Edge = S["LineageEdge"];

/** The columns from left to right, as a reader follows the amount's lineage. */
export const COLUMNS = [
  "sources",
  "facts",
  "law",
  "steps",
  "amount",
  "check",
] as const;
export type ColumnKey = (typeof COLUMNS)[number];

export const COLUMN_OF: Record<Node["kind"], ColumnKey> = {
  source: "sources",
  fact: "facts",
  decision: "facts",
  parameter: "law",
  section: "law",
  external_source: "law",
  step: "steps",
  amount: "amount",
  reproduction: "check",
  finding: "check",
};

export type Column = { key: ColumnKey; nodes: Node[] };

/** The nodes by column, each in the response's order; a column with no node is left out. */
export function columnsOf(nodes: Node[]): Column[] {
  return COLUMNS.map((key) => ({
    key,
    nodes: nodes.filter((node) => COLUMN_OF[node.kind] === key),
  })).filter((column) => column.nodes.length > 0);
}

export type Link = { id: string; relation: S["LineageRelation"] };

/**
 * For each node id, the nodes that feed it (`from`) and those it feeds (`usedBy`), each once:
 * two edges that differ only in the input they feed are one link.
 */
export function neighbours(edges: Edge[]) {
  const from = new Map<string, Link[]>();
  const usedBy = new Map<string, Link[]>();
  const add = (map: Map<string, Link[]>, key: string, link: Link) => {
    const links = map.get(key) ?? [];
    if (!links.some((l) => l.id === link.id && l.relation === link.relation))
      links.push(link);
    map.set(key, links);
  };
  for (const edge of edges) {
    add(from, edge.to_id, { id: edge.from_id, relation: edge.relation });
    add(usedBy, edge.from_id, { id: edge.to_id, relation: edge.relation });
  }
  return { from, usedBy };
}

/** A node's box relative to the graph's own box, in CSS pixels. */
export type Rect = { x: number; y: number; width: number; height: number };
type Point = { x: number; y: number };

export type Connector = {
  key: string;
  from: string;
  to: string;
  relation: S["LineageRelation"];
  start: Point;
  end: Point;
  d: string;
};

// How far a link within one column bends out into the gap beside it.
const BEND = 28;

/**
 * One cubic curve per linked pair of nodes: from the feeding node's right edge to the fed node's
 * left edge, or out and back on the right within one column. A node with no box yet (not laid
 * out, or jsdom, which has no layout) gets no connector rather than one drawn from the corner.
 */
export function connectorPaths(
  edges: Edge[],
  rects: Map<string, Rect>,
  columns: Map<string, number>,
): Connector[] {
  const drawn = new Map<string, Connector>();
  for (const edge of edges) {
    const key = `${edge.from_id}>${edge.to_id}>${edge.relation}`;
    if (drawn.has(key)) continue;
    const a = rects.get(edge.from_id);
    const b = rects.get(edge.to_id);
    const columnA = columns.get(edge.from_id);
    const columnB = columns.get(edge.to_id);
    if (!a || !b || columnA === undefined || columnB === undefined) continue;
    if (empty(a) || empty(b)) continue;
    const midA = a.y + a.height / 2;
    const midB = b.y + b.height / 2;
    let start: Point;
    let end: Point;
    let d: string;
    if (columnA === columnB) {
      start = { x: a.x + a.width, y: midA };
      end = { x: b.x + b.width, y: midB };
      d = curve(start, end, start.x + BEND, end.x + BEND);
    } else {
      // Left to right; a link back to an earlier column (not sent today) leaves from the left.
      const forward = columnA < columnB;
      start = { x: forward ? a.x + a.width : a.x, y: midA };
      end = { x: forward ? b.x : b.x + b.width, y: midB };
      const mid = start.x + (end.x - start.x) / 2;
      d = curve(start, end, mid, mid);
    }
    drawn.set(key, {
      key,
      from: edge.from_id,
      to: edge.to_id,
      relation: edge.relation,
      start,
      end,
      d,
    });
  }
  return [...drawn.values()];
}

const empty = (rect: Rect) => rect.width <= 0 || rect.height <= 0;

const round = (value: number) => Math.round(value * 10) / 10;

function curve(start: Point, end: Point, c1: number, c2: number) {
  const [x1, y1, x2, y2] = [start.x, start.y, end.x, end.y].map(round);
  return `M ${x1} ${y1} C ${round(c1)} ${y1}, ${round(c2)} ${y2}, ${x2} ${y2}`;
}
