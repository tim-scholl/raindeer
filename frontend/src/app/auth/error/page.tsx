import { getTranslations } from "next-intl/server";

import { PageTitle } from "@/components/shell/page-title";

export default async function Page() {
  const t = await getTranslations("auth.error");
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-16">
      <PageTitle>{t("title")}</PageTitle>
      <p>{t("body")}</p>
      {/* A plain link: the login route answers with a redirect to Keycloak. */}
      <a
        href="/auth/login"
        className="self-start rounded-lg bg-primary px-5 py-3 font-medium text-primary-foreground"
      >
        {t("retry")}
      </a>
    </main>
  );
}
