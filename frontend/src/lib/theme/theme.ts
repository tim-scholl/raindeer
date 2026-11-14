/**
 * The colour theme (ADR-0031): a presentation setting in a cookie the root layout reads, like the
 * locale's, so the server renders the chosen theme and nothing flashes. Without the cookie the
 * page follows the system (`prefers-color-scheme`).
 */
export const themes = ["light", "dark"] as const;
export type Theme = (typeof themes)[number];
export type ThemeChoice = Theme | "system";

export const THEME_COOKIE = "raindeer_theme";
const MAX_AGE = 60 * 60 * 24 * 365;

/** The theme a cookie value names, or null to follow the system. */
export function pickTheme(value: string | undefined): Theme | null {
  return (themes as readonly (string | undefined)[]).includes(value)
    ? (value as Theme)
    : null;
}

/** The `document.cookie` assignment that stores `choice`; "system" removes the cookie. */
export function themeCookie(choice: ThemeChoice): string {
  return choice === "system"
    ? `${THEME_COOKIE}=; path=/; max-age=0; samesite=lax`
    : `${THEME_COOKIE}=${choice}; path=/; max-age=${MAX_AGE}; samesite=lax`;
}
