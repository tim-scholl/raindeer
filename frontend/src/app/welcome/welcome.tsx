import { Languages, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";

import { SetupSteps } from "@/app/(app)/onboarding/setup-steps";
import { LogoMark, Wordmark } from "@/components/shell/logo";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { PageHeader } from "@/components/ui/page-header";

import { PreferencesForm } from "./preferences-form";

const deal = ["reads", "neverSignsIn", "neverSends"] as const;

/**
 * The deal screen (concept, user flow step 1): first after sign-in until onboarding is done. The
 * setup's first step: the mark, the deal, then the language and plain language as its one action.
 */
export function Welcome() {
  const t = useTranslations("auth.welcome");
  const tSetup = useTranslations("onboarding.setup");
  return (
    <div className="glow-header min-h-dvh">
      <main className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-10 sm:py-16">
        {/* The first load after sign-up: the tips light once (ADR-0032's brand moment). */}
        <span className="inline-flex items-center gap-2">
          <LogoMark animated />
          <Wordmark />
        </span>
        <SetupSteps current={1} />
        <div className="motion-stagger flex flex-col gap-6">
          <PageHeader title={t("title")} />
          <Card>
            <CardContent>
              <p id="welcome-deal" className="font-medium">
                {t("body")}
              </p>
              <ul
                aria-labelledby="welcome-deal"
                className="flex flex-col gap-3"
              >
                {deal.map((key) => (
                  <li key={key} className="flex items-center gap-3">
                    <IconTile icon={ShieldCheck} tone="success" size="sm" />
                    <span>{t(`deal.${key}`)}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <Card role="region" aria-labelledby="welcome-preferences">
            <CardHead
              icon={Languages}
              title={tSetup("preferences")}
              titleId="welcome-preferences"
              className="items-center"
            />
            <CardContent>
              <PreferencesForm />
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  );
}
