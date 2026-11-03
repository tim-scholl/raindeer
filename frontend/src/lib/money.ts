/**
 * Euros as typed (`850`, `850,50`, `1 200.5`) in cents, by string arithmetic so no float rounds
 * a cent away; null when it isn't a non-negative amount with at most two decimals.
 */
export function parseCents(text: string): number | null {
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(text.replace(/\s/g, ""));
  if (!match) return null;
  const cents =
    Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  return Number.isSafeInteger(cents) ? cents : null;
}

/** Cents as the text a money field shows, to prefill it: `850`, `850,50`. */
export function centsText(cents: number): string {
  const rest = cents % 100;
  return rest
    ? `${Math.floor(cents / 100)},${String(rest).padStart(2, "0")}`
    : String(cents / 100);
}
