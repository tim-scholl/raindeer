import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  contrast,
  declarations,
  over,
  parseHex,
  resolve,
  type Scheme,
  type TokenValues,
} from "@/lib/theme/contrast";

const css = readFileSync(join(import.meta.dirname, "globals.css"), "utf8");
const root = declarations(css, ":root");

// ADR-0031's rule: text and control labels 4.5:1, non-text marks and focus rings 3:1.
const TEXT = 4.5;
const MARK = 3;
const LARGE_TEXT = 3;

const surfaces = [
  "--background",
  "--card",
  "--popover",
  "--muted",
  "--secondary",
  "--sidebar",
  "--accent",
];

type Pair = { fg: string; bg: string; min: number; tint?: number };

/** Every foreground the components use, on every ground it appears on. */
const pairs: Pair[] = [
  // Body text, secondary text and links on every surface.
  ...[
    "--foreground",
    "--muted-foreground",
    "--primary",
    "--destructive",
  ].flatMap((fg) => surfaces.map((bg) => ({ fg, bg, min: TEXT }))),
  // Each surface's own foreground.
  { fg: "--card-foreground", bg: "--card", min: TEXT },
  { fg: "--popover-foreground", bg: "--popover", min: TEXT },
  { fg: "--secondary-foreground", bg: "--secondary", min: TEXT },
  { fg: "--accent-foreground", bg: "--accent", min: TEXT },
  { fg: "--sidebar-foreground", bg: "--sidebar", min: TEXT },
  { fg: "--sidebar-accent-foreground", bg: "--sidebar-accent", min: TEXT },
  { fg: "--sidebar-primary-foreground", bg: "--sidebar-primary", min: TEXT },
  // Filled controls and chips.
  { fg: "--primary-foreground", bg: "--primary", min: TEXT },
  { fg: "--brand-foreground", bg: "--brand", min: TEXT },
  // The wordmark's "AI", wherever the logo stands; set at 24 px and up, large text (3:1).
  ...["--background", "--card", "--sidebar"].map((bg) => ({
    fg: "--wordmark-ai",
    bg,
    min: LARGE_TEXT,
  })),
  { fg: "--brand-subtle-foreground", bg: "--brand-subtle", min: TEXT },
  // States: on their tint, and inline on a card or the ground.
  ...["success", "info", "warning", "danger"].flatMap((state) => [
    { fg: `--${state}-foreground`, bg: `--${state}`, min: TEXT },
    { fg: `--${state}-foreground`, bg: "--card", min: TEXT },
    { fg: `--${state}-foreground`, bg: "--background", min: TEXT },
  ]),
  // Tinted grounds the button and the review form paint (`bg-primary/10`, `bg-destructive/10`).
  { fg: "--primary", bg: "--card", tint: 0.1, min: TEXT },
  { fg: "--destructive", bg: "--card", tint: 0.1, min: TEXT },
  // Control borders and focus rings (WCAG 1.4.11).
  ...["--input", "--ring"].flatMap((fg) =>
    ["--background", "--card", "--popover", "--muted"].map((bg) => ({
      fg,
      bg,
      min: MARK,
    })),
  ),
  // The brand fill as a mark sits on cards; on the ground the primary marks instead.
  { fg: "--brand", bg: "--card", min: MARK },
  ...[1, 2, 3, 4, 5].map((n) => ({
    fg: `--chart-${n}`,
    bg: "--card",
    min: MARK,
  })),
];

function ratio(tokens: TokenValues, pair: Pair, scheme: Scheme) {
  const fg = resolve(tokens, pair.fg, scheme);
  const bg = resolve(tokens, pair.bg, scheme);
  // A tint is the foreground's own colour at `tint` over the ground, with the foreground on it.
  return contrast(fg, pair.tint ? over(fg, pair.tint, bg) : bg);
}

describe("contrast", () => {
  it("is the WCAG ratio", () => {
    expect(contrast(parseHex("#000"), parseHex("#fff"))).toBeCloseTo(21);
    expect(contrast(parseHex("#9284d9"), parseHex("#fffefb"))).toBeCloseTo(
      3.19,
      2,
    );
  });
});

describe("the tokens' contrast", () => {
  const tokens = root;
  it.each(["light", "dark"] as const)(
    "meets ADR-0031 in the %s theme",
    (scheme) => {
      const failing = pairs
        .map((pair) => ({ pair, value: ratio(tokens, pair, scheme) }))
        .filter(({ pair, value }) => value < pair.min)
        .map(
          ({ pair, value }) =>
            `${pair.fg} on ${pair.bg}${pair.tint ? `/${pair.tint}` : ""}: ${value.toFixed(2)} < ${pair.min}`,
        );
      expect(failing).toEqual([]);
    },
  );
});

describe("the tokens", () => {
  it("give both themes a value for every colour", () => {
    const colours = Object.keys(root).filter(
      (name) => !/^--(radius|motion|shadow-color|elevation|overlay)/.test(name),
    );
    for (const name of colours)
      for (const scheme of ["light", "dark"] as const)
        expect(() => resolve(root, name, scheme), name).not.toThrow();
  });

  it("keep the brand colour the owner gave in both themes", () => {
    expect(resolve(root, "--brand", "light")).toEqual(parseHex("#9284d9"));
    expect(resolve(root, "--brand", "dark")).toEqual(parseHex("#9284d9"));
  });
});
