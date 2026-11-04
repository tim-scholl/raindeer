import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { locales } from "@/i18n/locale";

const root = join(import.meta.dirname);

type Tree = { [key: string]: string | Tree };

function keys(tree: Tree, prefix = ""): string[] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string"
      ? [prefix + key]
      : keys(value, `${prefix}${key}.`),
  );
}

/** `area:key` for every message, per locale, from the JSON files on disk. */
function messageKeys(dir: string, locale: string): Set<string> {
  const files = readdirSync(join(dir, locale)).filter((file) =>
    file.endsWith(".json"),
  );
  return new Set(
    files.flatMap((file) => {
      const tree = JSON.parse(
        readFileSync(join(dir, locale, file), "utf8"),
      ) as Tree;
      return keys(tree).map((key) => `${file.replace(/\.json$/, "")}:${key}`);
    }),
  );
}

/** Keys some locale has and `locale` lacks, per locale. */
function missingKeys(
  perLocale: Record<string, Set<string>>,
): Record<string, string[]> {
  const all = new Set(Object.values(perLocale).flatMap((set) => [...set]));
  return Object.fromEntries(
    Object.entries(perLocale).map(([locale, set]) => [
      locale,
      [...all].filter((key) => !set.has(key)).sort(),
    ]),
  );
}

describe("messages", () => {
  it("has every key in fi, sv and en", () => {
    const perLocale = Object.fromEntries(
      locales.map((l) => [l, messageKeys(root, l)]),
    );
    expect(missingKeys(perLocale)).toEqual({ fi: [], sv: [], en: [] });
  });

  it("reports a key missing in one locale", () => {
    const missing = missingKeys({
      fi: new Set(["shell:a", "shell:b"]),
      sv: new Set(["shell:a"]),
      en: new Set(["shell:a", "shell:b"]),
    });
    expect(missing).toEqual({ fi: [], sv: ["shell:b"], en: [] });
  });
});
