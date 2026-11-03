import { getTranslations } from "next-intl/server";

import { PageTitle } from "@/components/shell/page-title";

import { Documents } from "./documents";

export default async function Page() {
  const t = await getTranslations("shell.nav");
  return (
    <div className="flex flex-col gap-6">
      <PageTitle>{t("documents")}</PageTitle>
      <Documents />
    </div>
  );
}
