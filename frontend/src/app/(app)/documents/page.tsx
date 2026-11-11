import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/ui/page-header";

import { Documents } from "./documents";

export default async function Page() {
  const t = await getTranslations("shell.nav");
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t("documents")} />
      <Documents />
    </div>
  );
}
