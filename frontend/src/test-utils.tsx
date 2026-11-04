import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import axe from "axe-core";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { expect } from "vitest";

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

export async function violations(container: Element) {
  const results = await axe.run(container);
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
