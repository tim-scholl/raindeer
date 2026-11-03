export const locales = ["fi", "sv", "en"] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = "fi";

/**
 * The user's language preference from `GET /v1/me` (ADR-0026), kept in a cookie so a page render
 * needs no API call: set at sign-in once onboarding is done, and when the deal screen saves it.
 */
export const LOCALE_COOKIE = "raindeer_locale";
export const localeCookieOptions = {
  sameSite: "lax",
  path: "/",
  maxAge: 60 * 60 * 24 * 365,
} as const;

const isLocale = (value: string | undefined): value is Locale =>
  (locales as readonly (string | undefined)[]).includes(value);

/**
 * The user's `preference` when it is a locale; else the first of `fi`, `sv`, `en` the browser asks
 * for, by `q` weight; else Finnish.
 */
export function pickLocale(
  acceptLanguage: string | null,
  preference?: string,
): Locale {
  if (isLocale(preference)) return preference;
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
  return ranges.map(({ language }) => language).find(isLocale) ?? defaultLocale;
}
