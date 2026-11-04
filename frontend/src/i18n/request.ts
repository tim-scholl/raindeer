import { getRequestConfig } from "next-intl/server";
import { cookies, headers } from "next/headers";

import { loadMessages } from "@/messages";

import { LOCALE_COOKIE, pickLocale } from "./locale";

export default getRequestConfig(async () => {
  const locale = pickLocale(
    (await headers()).get("accept-language"),
    (await cookies()).get(LOCALE_COOKIE)?.value,
  );
  // Timestamps show in Helsinki time (AGENTS.md); date-only values are formatted in UTC.
  return {
    locale,
    messages: await loadMessages(locale),
    timeZone: "Europe/Helsinki",
  };
});
