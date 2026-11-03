export const locales = ["fi", "sv", "en"] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = "fi";

/** The first of `fi`, `sv`, `en` the browser asks for, by `q` weight; else Finnish. */
export function pickLocale(acceptLanguage: string | null): Locale {
  const ranges = (acceptLanguage ?? "")
    .split(",")
    .map((entry) => {
      const [range, ...params] = entry.trim().toLowerCase().split(";");
      const q = params.find((p) => p.trim().startsWith("q="));
      return {
        language: range.split("-")[0],
        q: q ? Number(q.trim().slice(2)) : 1,
      };
    })
    .filter(({ q }) => q > 0)
    .sort((a, b) => b.q - a.q);
  const match = ranges.find(({ language }) =>
    (locales as readonly string[]).includes(language),
  );
  return (match?.language as Locale | undefined) ?? defaultLocale;
}
