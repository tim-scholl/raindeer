import { createTranslator } from "next-intl";

import { locales } from "@/i18n/locale";
import { Logo } from "@/components/shell/logo";
import { Card, CardContent } from "@/components/ui/card";
import { loadMessages } from "@/messages";

import { Retry } from "./retry";

/**
 * The service worker's fallback for a page that can't load offline. It is precached once, so
 * it shows every locale instead of the one in the cookie at install time.
 */
export default async function Page() {
  return (
    <div className="glow-header min-h-dvh">
      <main className="motion-stagger mx-auto flex max-w-xl flex-col gap-6 px-4 py-10 sm:py-16">
        <Logo />
        {await Promise.all(
          locales.map(async (locale) => {
            const t = createTranslator({
              locale,
              messages: await loadMessages(locale),
              namespace: "pwa",
            });
            return (
              <section key={locale} lang={locale}>
                <Card>
                  <CardContent>
                    <h1 className="type-title">{t("offlineTitle")}</h1>
                    <p className="text-secondary-foreground">{t("offline")}</p>
                    <Retry>{t("retry")}</Retry>
                  </CardContent>
                </Card>
              </section>
            );
          }),
        )}
      </main>
    </div>
  );
}
