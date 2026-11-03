import { getTranslations } from "next-intl/server";

import { PageTitle } from "@/components/shell/page-title";

export default async function Page() {
  const t = await getTranslations("shell.nav");
  return <PageTitle>{t("documents")}</PageTitle>;
}
