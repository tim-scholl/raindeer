import { getTranslations } from "next-intl/server";

import { PreferencesForm } from "@/app/welcome/preferences-form";
import { PageTitle } from "@/components/shell/page-title";
import { accountConsoleUrl } from "@/lib/session/oidc";

import { Account } from "./account";

export default async function Page() {
  const t = await getTranslations("settings");
  return (
    <div className="flex max-w-xl flex-col gap-8">
      <PageTitle>{t("title")}</PageTitle>
      <PreferencesForm settings />
      <Account consoleUrl={accountConsoleUrl} />
    </div>
  );
}
