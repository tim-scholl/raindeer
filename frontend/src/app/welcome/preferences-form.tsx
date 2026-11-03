"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  LOCALE_COOKIE,
  localeCookieOptions,
  locales,
  type Locale,
} from "@/i18n/locale";
import { api } from "@/lib/api/client";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";

/** Language and plain language (`update_preferences`), then on to the questionnaire. */
export function PreferencesForm() {
  const t = useTranslations("auth.welcome");
  const tErrors = useTranslations("errors");
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/v1/me")),
  });
  const update = useCommand("update_preferences");
  const [locale, setLocale] = useState(useLocale() as Locale);
  const [plain, setPlain] = useState<boolean>();
  const plainLanguage = plain ?? me.data?.plain_language;

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate(
      { locale, plain_language: plainLanguage },
      {
        onSuccess: () => {
          document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=${localeCookieOptions.maxAge}; samesite=lax`;
          // A full load: the root layout renders the messages in the new locale.
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination
          location.assign("/onboarding");
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 font-medium">{t("language")}</legend>
        {locales.map((option) => (
          <label
            key={option}
            lang={option}
            className="flex min-h-11 items-center gap-3 rounded-[10px] border border-input bg-card px-4"
          >
            <input
              type="radio"
              name="locale"
              value={option}
              checked={locale === option}
              onChange={() => setLocale(option)}
              className="size-4 accent-primary"
            />
            {t(`languages.${option}`)}
          </label>
        ))}
      </fieldset>
      <label className="flex items-start gap-3">
        <input
          type="checkbox"
          checked={plainLanguage ?? false}
          onChange={(event) => setPlain(event.target.checked)}
          aria-describedby="plain-language-hint"
          className="mt-1 size-4 accent-primary"
        />
        <span className="flex flex-col">
          <span className="font-medium">{t("plainLanguage")}</span>
          <span
            id="plain-language-hint"
            className="text-sm text-muted-foreground"
          >
            {t("plainLanguageHint")}
          </span>
        </span>
      </label>
      {update.isError && <p role="alert">{tErrors(errorKey(update.error))}</p>}
      <Button type="submit" disabled={update.isPending} className="self-start">
        {t("continue")}
      </Button>
    </form>
  );
}
