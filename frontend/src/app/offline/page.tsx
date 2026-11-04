import { createTranslator } from "next-intl";

import { locales } from "@/i18n/locale";
import { loadMessages } from "@/messages";

import { Retry } from "./retry";

/**
 * The service worker's fallback for a page that can't load offline. It is precached once, so
 * it shows every locale instead of the one in the cookie at install time.
 */
export default async function Page() {
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-8 px-4 py-16">
      {await Promise.all(
        locales.map(async (locale) => {
          const t = createTranslator({
            locale,
            messages: await loadMessages(locale),
            namespace: "pwa",
          });
          return (
            <section key={locale} lang={locale} className="flex flex-col gap-3">
              <h1 className="font-heading text-2xl font-medium">
                {t("offlineTitle")}
              </h1>
              <p className="text-secondary-foreground">{t("offline")}</p>
              <Retry>{t("retry")}</Retry>
            </section>
          );
        }),
      )}
    </main>
  );
}
