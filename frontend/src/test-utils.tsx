import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import axe from "axe-core";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { expect, vi } from "vitest";

import type { Locale } from "@/i18n/locale";
import en from "@/messages/en";
import fi from "@/messages/fi";
import sv from "@/messages/sv";

export const messages = { fi, sv, en };

/** Renders `ui` as the app does: messages in `locale`, Helsinki time, a fresh query cache. */
export function renderIn(locale: Locale, ui: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <NextIntlClientProvider
      locale={locale}
      messages={messages[locale]}
      timeZone="Europe/Helsinki"
      // A missing message or argument fails the test instead of rendering its key.
      onError={(error) => {
        throw error;
      }}
    >
      <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/**
 * Every text `element` holds from now until `ms` have passed on fake timers, in order and without
 * repeats: a figure that counted up to its value would show its steps here (ADR-0032).
 */
export async function textsOver(element: Element, ms = 1000) {
  const seen = [element.textContent ?? ""];
  const record = () => {
    const now = element.textContent ?? "";
    if (now !== seen.at(-1)) seen.push(now);
  };
  const observer = new MutationObserver(record);
  observer.observe(element, {
    subtree: true,
    childList: true,
    characterData: true,
  });
  vi.useFakeTimers();
  try {
    // In steps of a frame, so a timer or an animation frame that changed the text would run.
    for (let elapsed = 0; elapsed < ms; elapsed += 16)
      await act(() => vi.advanceTimersByTimeAsync(16));
  } finally {
    vi.useRealTimers();
    observer.disconnect();
  }
  record();
  return seen;
}

// `iframes: false` where a frame shows the browser's own content (a PDF): jsdom can't reach into it.
export async function violations(
  container: Element,
  options: axe.RunOptions = {},
) {
  const results = await axe.run(container, options);
  return results.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => n.html).join(", ")}`,
  );
}

/**
 * Fails if `element`'s text has a digit outside `values`: the formatted values it was given, as
 * literals. A card that computed or invented a number or date would leave one behind.
 */
export function expectOnlyValues(element: Element, values: string[]) {
  // Intl uses no-break and narrow no-break spaces; compare with plain ones.
  const plain = (text: string) => text.replace(/\s+/g, " ");
  let text = plain(element.textContent ?? "");
  for (const value of values) {
    expect(text).toContain(plain(value));
    text = text.replaceAll(plain(value), "");
  }
  expect(text).not.toMatch(/\d/);
}
