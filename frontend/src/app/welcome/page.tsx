import { getTranslations } from "next-intl/server";

import { PageTitle } from "@/components/shell/page-title";

import { PreferencesForm } from "./preferences-form";

/** The deal screen (concept, user flow step 1): first after sign-in until onboarding is done. */
export default async function Page() {
  const t = await getTranslations("auth.welcome");
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-16">
      <PageTitle>{t("title")}</PageTitle>
      <p>{t("body")}</p>
      <ul className="flex list-disc flex-col gap-2 pl-5">
        <li>{t("deal.reads")}</li>
        <li>{t("deal.neverSignsIn")}</li>
        <li>{t("deal.neverSends")}</li>
      </ul>
      <PreferencesForm />
    </main>
  );
}
