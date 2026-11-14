import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { declarations } from "@/lib/theme/contrast";

// The Keycloak login theme (ADR-0030) can't import the app's CSS, so it carries a copy of the
// tokens; this keeps the copy equal to globals.css, which the contrast test covers.
const theme = readFileSync(
  join(
    import.meta.dirname,
    "../../../infra/keycloak/themes/raindeer/login/resources/css/raindeer.css",
  ),
  "utf8",
);
const globals = readFileSync(join(import.meta.dirname, "globals.css"), "utf8");
// The colours are on `:root`, the easings in the first `@theme` block.
const app = {
  ...declarations(globals, "@theme"),
  ...declarations(globals, ":root"),
};
const copied = declarations(theme, ":root");

const required = [
  "--background",
  "--foreground",
  "--card",
  "--muted-foreground",
  "--primary",
  "--primary-foreground",
  "--border",
  "--input",
  "--ring",
  "--danger",
  "--danger-foreground",
  "--hero-from",
  "--hero-via",
  "--hero-to",
  "--hero-foreground",
  "--hero-muted-foreground",
  "--ease-enter",
];

describe("the Keycloak login theme", () => {
  it("copies the app's tokens unchanged", () => {
    for (const name of required) expect(copied).toHaveProperty(name);
    const differing = Object.entries(copied)
      .filter(([name]) => name in app)
      .filter(([name, value]) => app[name] !== value)
      .map(([name, value]) => `${name}: ${value} != ${app[name]}`);
    expect(differing).toEqual([]);
  });

  it("loads nothing from another origin", () => {
    expect(theme).not.toMatch(/@import/);
    expect(theme).not.toMatch(/url\(\s*["']?(https?:)?\/\//);
  });

  it("has a reduced-motion form", () => {
    expect(theme).toMatch(/@media \(prefers-reduced-motion: reduce\)/);
  });
});
