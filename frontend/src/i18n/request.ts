import { getRequestConfig } from "next-intl/server";
import { headers } from "next/headers";

import { loadMessages } from "@/messages";

import { pickLocale } from "./locale";

// shortcut: Accept-Language only; the user's preference from `GET /v1/me` comes first once the
// session exists; moved from 8.4 to 8.6 with the preferences (owner, 2026-11-03).
export default getRequestConfig(async () => {
  const locale = pickLocale((await headers()).get("accept-language"));
  // Timestamps show in Helsinki time (AGENTS.md); date-only values are formatted in UTC.
  return {
    locale,
    messages: await loadMessages(locale),
    timeZone: "Europe/Helsinki",
  };
});
