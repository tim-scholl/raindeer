import { getTranslations } from "next-intl/server";
import Link from "next/link";

import { PageTitle } from "@/components/shell/page-title";

/** The deal screen (concept, user flow step 1): first after sign-in until onboarding is done. */
export default async function Page() {
  const t = await getTranslations("auth.welcome");
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-16">
      <PageTitle>{t("title")}</PageTitle>
      <p>{t("body")}</p>
      {/* shortcut: goes to Now; 8.6 fills this screen and leads to onboarding. */}
      <Link
        href="/now"
        className="self-start rounded-lg bg-primary px-5 py-3 font-medium text-primary-foreground"
      >
        {t("continue")}
      </Link>
    </main>
  );
}
