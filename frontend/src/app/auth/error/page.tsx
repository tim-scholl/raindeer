import { CircleAlert } from "lucide-react";
import { useTranslations } from "next-intl";

import { Logo } from "@/components/shell/logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { PageHeader } from "@/components/ui/page-header";

export default function Page() {
  const t = useTranslations("auth.error");
  return (
    <div className="glow-header min-h-dvh">
      <main className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-10 sm:py-16">
        <Logo />
        <Card className="motion-enter">
          <CardContent className="items-start gap-4">
            <IconTile icon={CircleAlert} tone="warning" />
            <PageHeader title={t("title")} description={t("body")} />
            {/* A plain link: the login route answers with a redirect to Keycloak. */}
            <Button asChild>
              <a href="/auth/login">{t("retry")}</a>
            </Button>
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
