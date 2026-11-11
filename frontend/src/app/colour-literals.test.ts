import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

const src = join(import.meta.dirname, "..");

// ADR-0031: colours live in the tokens; the web manifest needs literal values. Tests may
// name colours to check them, and the generated API schema is not ours.
const allowed = new Set([
  "app/globals.css",
  "app/manifest.ts",
  "lib/api/schema.d.ts",
]);
const isTest = (path: string) => /\.test\.tsx?$/.test(path);

const palette =
  "red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|slate|gray|zinc|neutral|stone|black|white";

const patterns: [string, RegExp][] = [
  ["hex", /#[0-9a-f]{3,8}\b(?![-\w])/i],
  ["colour function", /\b(rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(/],
  [
    "Tailwind palette class",
    new RegExp(
      `\\b(bg|text|border|ring|outline|fill|stroke|from|via|to|shadow|decoration|divide|accent|caret)-(${palette})(-\\d{2,3})?(?![-\\w])`,
    ),
  ],
  [
    "named colour",
    new RegExp(
      `(\\b(color|background|background-color|backgroundColor|border-color|borderColor|fill|stroke)\\s*:\\s*["']?|-\\[)(${palette}|grey|silver|maroon|navy|olive|aqua)\\b`,
      "i",
    ),
  ],
  [
    "SVG paint",
    /\b(fill|stroke|stop-color|color)=["'](?!none|currentColor|transparent|inherit|var\(|url\()[^"']+["']/,
  ],
];

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return files(path);
    return /\.(tsx?|css|svg)$/.test(entry.name) ? [path] : [];
  });
}

/** `file:line: kind: text` for every colour written outside the tokens. */
function colourLiterals(paths: string[], read: (path: string) => string) {
  return paths.flatMap((path) => {
    const name = relative(src, path);
    if (allowed.has(name) || isTest(name)) return [];
    return read(path)
      .split("\n")
      .flatMap((line, index) =>
        patterns
          .filter(([, pattern]) => pattern.test(line))
          .map(([kind]) => `${name}:${index + 1}: ${kind}: ${line.trim()}`),
      );
  });
}

describe("colours", () => {
  it("are written only in globals.css and the manifest", () => {
    expect(
      colourLiterals(files(src), (path) => readFileSync(path, "utf8")),
    ).toEqual([]);
  });

  it.each([
    ['<div style={{ color: "#1d4f91" }} />', "hex"],
    ['<span className="bg-black/10" />', "Tailwind palette class"],
    ['<span className="text-white" />', "Tailwind palette class"],
    ["const shade = 'oklch(0.5 0.1 270)';", "colour function"],
    ['<circle fill="#9184d9" />', "hex"],
    ['<path stroke="white" />', "SVG paint"],
    ['<p style={{ color: "red" }} />', "named colour"],
    ["  background-color: white;", "named colour"],
    ['<span className="text-[navy]" />', "named colour"],
  ])("are caught in %s", (line, kind) => {
    const found = colourLiterals([join(src, "components/x.tsx")], () => line);
    expect(found.join()).toContain(kind);
  });

  it.each([
    '<path stroke="currentColor" fill="none" />',
    '<circle fill="var(--brand)" />',
    '<span className="bg-primary/10 text-white-space" />',
    'href="#main"',
  ])("allow tokens: %s", (line) => {
    expect(colourLiterals([join(src, "components/x.tsx")], () => line)).toEqual(
      [],
    );
  });
});
