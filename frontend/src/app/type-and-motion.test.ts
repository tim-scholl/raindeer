import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

const src = join(import.meta.dirname, "..");

// ADR-0032: no serif is left in the app; headings and figures take the type scale (`type-*` in
// globals.css) and no size of their own; keyframes live in globals.css and reduced-motion.css, and
// screens use the motion utilities. Tests may name what they check.
const stylesheets = new Set(["app/globals.css", "app/reduced-motion.css"]);
const generated = new Set(["lib/api/schema.d.ts"]);
const isTest = (path: string) => /\.test\.tsx?$/.test(path);

const SIZE =
  /(?<![\w-])text-(xs|sm|base|lg|xl|[2-9]xl|\[[^\]]*(\d(px|rem|em)|clamp\(|var\()[^\]]*\]|\(length:[^)]*\))(?![\w-])/;
// A size that only a heading or a figure would take: outside the stylesheets, only the wordmark,
// which is the logo's lettering and not on the scale.
const LARGE = /(?<![\w-])text-(xl|[2-9]xl)(?![\w-])|fontSize\s*:/g;
const wordmark = new Set([
  "components/shell/logo.tsx",
  "app/styleguide/styleguide.tsx",
]);
const SCALE = /(?<![\w-])type-(display|title|section|item|body|small|eyebrow)/;

type Finding = [kind: string, text: string];

/** What a file writes against the rules: a kind and the text that shows it. */
function findings(name: string, text: string): Finding[] {
  const found: Finding[] = [];
  const add = (kind: string, matches: Iterable<RegExpMatchArray>) => {
    for (const match of matches)
      found.push([kind, match[0].replace(/\s+/g, " ").slice(0, 120)]);
  };
  add(
    "serif family",
    text.matchAll(
      /(?<!sans-)\bserif\b|\bGeorgia\b|Times New Roman|\bNewsreader\b|\bfont-serif\b/g,
    ),
  );
  if (!stylesheets.has(name)) {
    add("keyframes outside the stylesheets", text.matchAll(/@keyframes\b/g));
    add(
      "an animation written in a component",
      text.matchAll(/\banimate-\[[^\]]*\]|\.animate\(/g),
    );
    if (!wordmark.has(name))
      add(
        "a heading or figure size outside the type scale",
        text.matchAll(LARGE),
      );
    add(
      "the heading family set by hand",
      text.matchAll(/(?<![\w-])font-heading(?![\w-])/g),
    );
    // A heading's opening tag, and any class list (a string on one line) that takes the scale.
    const sized = (matches: Iterable<RegExpMatchArray>) =>
      [...matches].filter((match) => SIZE.test(match[0]));
    add(
      "a heading size outside the type scale",
      sized(
        text.matchAll(
          /<(h[1-6]|CardTitle|SheetTitle|PageTitle)\b(?:=>|[^>])*>/g,
        ),
      ),
    );
    add(
      "a size next to a type-scale utility",
      sized(
        [...text.matchAll(/"[^"\n]*"/g)].filter((match) =>
          SCALE.test(match[0]),
        ),
      ),
    );
  }
  return found;
}

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return files(path);
    return /\.(tsx?|css)$/.test(entry.name) ? [path] : [];
  });
}

describe("type and motion", () => {
  it("keep to ADR-0032 in every source file", () => {
    const all = files(src).flatMap((path) => {
      const name = relative(src, path);
      if (isTest(name) || generated.has(name)) return [];
      return findings(name, readFileSync(path, "utf8")).map(
        ([kind, text]) => `${name}: ${kind}: ${text}`,
      );
    });
    expect(all).toEqual([]);
  });

  it.each([
    ["font-family: var(--font-x), Georgia, serif;", "serif family"],
    ['const newsreader = Newsreader({ subsets: ["latin"] });', "serif family"],
    ['<p className="font-serif" />', "serif family"],
    [
      '<h2 id={id} className="text-xl font-medium">',
      "a heading size outside the type scale",
    ],
    [
      '<h3\n  onClick={() => open()}\n  className="text-[15px]"\n>',
      "a heading size outside the type scale",
    ],
    [
      '<CardTitle className="text-2xl">',
      "a heading size outside the type scale",
    ],
    [
      '<p className="type-section text-lg">',
      "a size next to a type-scale utility",
    ],
    ['<p className="font-heading">', "the heading family set by hand"],
    [
      '<p className="text-4xl font-semibold">',
      "a heading or figure size outside the type scale",
    ],
    [
      'cn("type-display", big && "text-5xl")',
      "a heading or figure size outside the type scale",
    ],
    ["<p style={{ fontSize: 40 }} />", "a heading or figure size outside"],
    [
      '<h2 className="text-[clamp(1rem,2vw,2rem)]">',
      "a heading size outside the type scale",
    ],
    [
      '<h2 className="text-(length:--big)">',
      "a heading size outside the type scale",
    ],
    ["@keyframes wobble { to { rotate: 3deg; } }", "keyframes outside"],
    ['<div className="animate-[wobble_1s]" />', "an animation written"],
    ["element.animate([{ opacity: 0 }], 200);", "an animation written"],
  ])("catch %s", (text, kind) => {
    const found = findings("components/x.tsx", text);
    expect(found.map(([name]) => name).join()).toContain(kind);
  });

  it.each([
    "font-family: var(--font-x), system-ui, sans-serif;",
    '<h2 id={id} className="type-section first-letter:uppercase">',
    '<h3 className="type-item text-foreground">',
    '<p className="text-sm text-muted-foreground">',
    '<div className="motion-enter animate-spin" />',
    '<p className="type-eyebrow text-brand-subtle-foreground">',
  ])("allow %s", (text) => {
    expect(findings("components/x.tsx", text)).toEqual([]);
  });

  it("allows keyframes in the two stylesheets only", () => {
    const css = "@keyframes rise { from { opacity: 0; } }";
    expect(findings("app/globals.css", css)).toEqual([]);
    expect(findings("app/reduced-motion.css", css)).toEqual([]);
    expect(findings("app/other.css", css)).not.toEqual([]);
  });
});
