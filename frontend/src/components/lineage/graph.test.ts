import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import { lineage, nodeIds } from "./fixtures";
import { columnsOf, connectorPaths, neighbours, type Rect } from "./graph";

type S = components["schemas"];

const edge = (
  from_id: string,
  to_id: string,
  relation: S["LineageRelation"] = "input_of",
  input_name: string | null = null,
): S["LineageEdge"] => ({
  from_id,
  to_id,
  relation,
  input_name,
  subsection: null,
});

const rect = (x: number, y: number, width = 100, height = 40): Rect => ({
  x,
  y,
  width,
  height,
});

describe("columnsOf", () => {
  it("puts each node in its kind's column, in the response's order, and leaves out empty columns", () => {
    const columns = columnsOf(lineage.nodes);
    expect(columns.map((column) => column.key)).toEqual([
      "sources",
      "facts",
      "law",
      "steps",
      "amount",
      "check",
    ]);
    const ids = Object.fromEntries(
      columns.map((column) => [column.key, column.nodes.map((n) => n.id)]),
    );
    expect(ids.sources).toEqual([
      nodeIds.decisionDocument,
      nodeIds.leaseDocument,
      nodeIds.answer,
    ]);
    expect(ids.facts).toEqual([
      nodeIds.decision,
      nodeIds.rent,
      nodeIds.oldRent,
      nodeIds.municipality,
    ]);
    expect(ids.check).toEqual([nodeIds.reproduction, nodeIds.finding]);
  });

  it("has no decision check column without a reproduction", () => {
    const nodes = lineage.nodes.filter(
      (node) => node.kind !== "reproduction" && node.kind !== "finding",
    );
    expect(columnsOf(nodes).map((column) => column.key)).not.toContain("check");
  });
});

describe("neighbours", () => {
  it("lists what feeds a node and what it feeds, once each, in the edges' order", () => {
    const { from, usedBy } = neighbours([
      edge("a", "c", "input_of", "rent"),
      edge("a", "c", "input_of", "water"),
      edge("b", "c"),
      edge("c", "d", "result_of"),
    ]);
    expect(from.get("c")).toEqual([
      { id: "a", relation: "input_of" },
      { id: "b", relation: "input_of" },
    ]);
    expect(usedBy.get("a")).toEqual([{ id: "c", relation: "input_of" }]);
    expect(usedBy.get("c")).toEqual([{ id: "d", relation: "result_of" }]);
    expect(from.get("a")).toBeUndefined();
  });
});

describe("connectorPaths", () => {
  const columns = new Map([
    ["a", 0],
    ["b", 0],
    ["c", 1],
  ]);

  it("joins a node's right edge to the next column's left edge", () => {
    const rects = new Map([
      ["a", rect(0, 0)],
      ["c", rect(200, 100)],
    ]);
    const [path] = connectorPaths([edge("a", "c")], rects, columns);
    expect(path).toMatchObject({ from: "a", to: "c", relation: "input_of" });
    expect(path!.start).toEqual({ x: 100, y: 20 });
    expect(path!.end).toEqual({ x: 200, y: 120 });
    expect(path!.d).toBe("M 100 20 C 150 20, 150 120, 200 120");
  });

  it("bends a link within one column out on its right side", () => {
    const rects = new Map([
      ["a", rect(0, 0)],
      ["b", rect(0, 80)],
    ]);
    const [path] = connectorPaths([edge("a", "b")], rects, columns);
    expect(path!.d).toBe("M 100 20 C 128 20, 128 100, 100 100");
  });

  it("draws one connector for edges that differ only in the input they feed", () => {
    const rects = new Map([
      ["a", rect(0, 0)],
      ["c", rect(200, 0)],
    ]);
    expect(
      connectorPaths(
        [edge("a", "c", "input_of", "rent"), edge("a", "c", "input_of", "x")],
        rects,
        columns,
      ),
    ).toHaveLength(1);
  });

  it("draws nothing for a node without a size or a position (jsdom, a node not laid out)", () => {
    const zero = new Map([
      ["a", rect(0, 0, 0, 0)],
      ["c", rect(0, 0, 0, 0)],
    ]);
    expect(connectorPaths([edge("a", "c")], zero, columns)).toEqual([]);
    expect(connectorPaths([edge("a", "zzz")], zero, columns)).toEqual([]);
    expect(connectorPaths([edge("a", "c")], new Map(), new Map())).toEqual([]);
  });
});
