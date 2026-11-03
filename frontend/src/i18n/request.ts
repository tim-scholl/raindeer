import { getRequestConfig } from "next-intl/server";
import { headers } from "next/headers";

import { loadMessages } from "@/messages";

import { pickLocale } from "./locale";

// shortcut: Accept-Language only; the user's preference from `GET /v1/me` comes first once the
// session exists (task 8.4, ADR-0026).
export default getRequestConfig(async () => {
  const locale = pickLocale((await headers()).get("accept-language"));
  return { locale, messages: await loadMessages(locale) };
});
