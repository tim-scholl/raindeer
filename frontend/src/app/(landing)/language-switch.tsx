"use client";

import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { SegmentedControl } from "@/components/ui/segmented-control";
import {
  LOCALE_COOKIE,
  localeCookieOptions,
  locales,
  type Locale,
} from "@/i18n/locale";

/**
 * The landing page's language: signed out there is no profile to save it to, so it goes into the
 * locale cookie the request config reads (ADR-0030), and the server renders the page again.
 */
export function LanguageSwitch({ className }: { className?: string }) {
  const t = useTranslations();
  const router = useRouter();
  const [locale, setLocale] = useState(useLocale() as Locale);
  return (
    <SegmentedControl<Locale>
      label={t("landing.language")}
      value={locale}
      onValueChange={(next) => {
        setLocale(next);
        document.cookie = `${LOCALE_COOKIE}=${next}; path=/; max-age=${localeCookieOptions.maxAge}; samesite=lax`;
        router.refresh();
      }}
      className={className}
      options={locales.map((option) => ({
        value: option,
        label: t(`auth.welcome.languages.${option}`),
        lang: option,
      }))}
    />
  );
}
