import type { Locale } from "@/i18n/locale";

import type en from "./en";

export type Messages = typeof en;

const byLocale: Record<Locale, () => Promise<{ default: Messages }>> = {
  fi: () => import("./fi"),
  sv: () => import("./sv"),
  en: () => import("./en"),
};

export async function loadMessages(locale: Locale): Promise<Messages> {
  return (await byLocale[locale]()).default;
}
