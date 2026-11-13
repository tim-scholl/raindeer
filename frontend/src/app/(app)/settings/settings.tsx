"use client";

import { Languages, Palette } from "lucide-react";
import { useTranslations } from "next-intl";

import { PreferencesForm } from "@/app/welcome/preferences-form";
import { ThemeSwitch } from "@/components/shell/theme-switch";
import { PageHeader } from "@/components/ui/page-header";

import { Account } from "./account";
import { SettingsCard } from "./settings-card";

/** Appearance, language and reading, and the account, each on a card (task 10.12a). */
export function Settings({ consoleUrl }: { consoleUrl: string }) {
  const t = useTranslations("settings");
  const tTheme = useTranslations("shell.theme");
  return (
    <div className="motion-stagger flex max-w-xl flex-col gap-6">
      <PageHeader band title={t("title")} />
      {/* The same switch as the user menu's: the cookie holds it across a reload and a sign-out. */}
      <SettingsCard icon={Palette} title={tTheme("label")}>
        {/* Below 640 px without its icons: "Järjestelmä" doesn't fit a phone's card beside them. */}
        <ThemeSwitch className="max-sm:[&_svg]:hidden" />
      </SettingsCard>
      <SettingsCard icon={Languages} title={t("reading.title")}>
        <PreferencesForm settings />
      </SettingsCard>
      <Account consoleUrl={consoleUrl} />
    </div>
  );
}
