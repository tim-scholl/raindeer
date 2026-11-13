"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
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
import { cn } from "@/lib/utils";

/**
 * Language and plain language (`update_preferences`), then on to the questionnaire; in
 * `settings`, email reminders too, re-rendered in place in the chosen language.
 */
export function PreferencesForm({ settings = false }: { settings?: boolean }) {
  const t = useTranslations("auth.welcome");
  const tSettings = useTranslations("settings");
  const router = useRouter();
  const tErrors = useTranslations("errors");
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/v1/me")),
  });
  const update = useCommand("update_preferences");
  const [locale, setLocale] = useState(useLocale() as Locale);
  const [plain, setPlain] = useState<boolean>();
  const plainLanguage = plain ?? me.data?.plain_language;
  const [email, setEmail] = useState<boolean>();
  const emailReminders = email ?? me.data?.email_reminders;

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate(
      settings
        ? {
            locale,
            plain_language: plainLanguage,
            email_reminders: emailReminders,
          }
        : { locale, plain_language: plainLanguage },
      {
        onSuccess: () => {
          document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=${localeCookieOptions.maxAge}; samesite=lax`;
          // The server components render again with the new locale's messages, without a reload.
          if (settings) return router.refresh();
          // A full load: the root layout renders the messages in the new locale.
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination
          location.assign("/onboarding");
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <fieldset className="grid gap-2 sm:grid-cols-3">
        <legend className="mb-2 font-medium">{t("language")}</legend>
        {locales.map((option) => (
          <label
            key={option}
            lang={option}
            // The chosen language is the one that leads, as `Card`'s `highlighted`.
            data-highlighted={locale === option || undefined}
            className={cn(
              "flex min-h-11 items-center gap-3 rounded-xl border px-4 has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
              locale === option
                ? "border-brand bg-brand-subtle"
                : "border-input bg-card",
            )}
          >
            <input
              type="radio"
              name="locale"
              value={option}
              checked={locale === option}
              onChange={() => {
                setLocale(option);
                update.reset();
              }}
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
          onChange={(event) => {
            setPlain(event.target.checked);
            update.reset();
          }}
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
      {settings && (
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            checked={emailReminders ?? false}
            onChange={(event) => {
              setEmail(event.target.checked);
              update.reset();
            }}
            aria-describedby="email-reminders-hint"
            className="mt-1 size-4 accent-primary"
          />
          <span className="flex flex-col">
            <span className="font-medium">{tSettings("emailReminders")}</span>
            <span
              id="email-reminders-hint"
              className="text-sm text-muted-foreground"
            >
              {tSettings("emailRemindersHint")}
            </span>
          </span>
        </label>
      )}
      {update.isError && <p role="alert">{tErrors(errorKey(update.error))}</p>}
      {settings && (
        <p role="status">{update.isSuccess ? tSettings("saved") : ""}</p>
      )}
      <Button type="submit" disabled={update.isPending} className="self-start">
        {settings ? tSettings("save") : t("continue")}
      </Button>
    </form>
  );
}
