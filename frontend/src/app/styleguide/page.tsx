import type { Metadata } from "next";
import { createTranslator } from "next-intl";
import { notFound } from "next/navigation";

import type { Locale } from "@/i18n/locale";
import type { Messages } from "@/messages";
import en from "@/messages/en";
import fi from "@/messages/fi";
import sv from "@/messages/sv";

import type { Specimen } from "./refresh";
import { Styleguide } from "./styleguide";

export const metadata: Metadata = {
  title: "Components · rAIndeer",
  robots: { index: false },
};

const messages: Record<Locale, Messages> = { fi, sv, en };

// TEST values, formatted as the app formats an engine's values (components/objects/format.ts).
const TODAY = "2026-11-11";
const DUE = "2026-11-17";
const AMOUNT = 1506.55;

/** Now's own headings, an amount and dates in one language, for the type specimen. */
function specimen(locale: Locale): Specimen {
  const t = createTranslator({ locale, messages: messages[locale] });
  const date = new Intl.DateTimeFormat(locale, {
    dateStyle: "long",
    timeZone: "UTC",
  });
  const money = new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "EUR",
  });
  return {
    today: date.format(new Date(`${TODAY}T00:00:00Z`)),
    title: t("now.title"),
    expectedLabel: t("now.expected.label"),
    expectedNote: t("now.expected.note"),
    amount: money.format(AMOUNT),
    deadlinesLabel: t("now.deadlines.label"),
    next: t("now.deadlines.next", {
      what: t("objects.deadlineKind.appeal"),
    }),
    due: `${date.format(new Date(`${DUE}T00:00:00Z`))} · ${t("objects.due.in", { days: 6 })}`,
    startTitle: t("now.start.title"),
    startProgress: t("now.start.progress", { done: 1 }),
    startIntro: t("now.start.intro"),
    stepTitle: t("now.start.document.title"),
    stepBody: t("now.start.document.body"),
    stepStatus: t("now.start.status.next"),
    action: t("now.start.questions.action"),
    tagline: t("shell.tagline"),
  };
}

/**
 * The component page (ADR-0031, ADR-0032): every token and shared component in both themes, the
 * reference for phase 10's screens. Development only: a production build answers 404. Not
 * user-facing, so its own labels are English; the components it shows use the app's messages.
 */
export default function Page() {
  if (process.env.NODE_ENV === "production") notFound();
  return (
    <Styleguide
      specimens={{ fi: specimen("fi"), sv: specimen("sv"), en: specimen("en") }}
    />
  );
}
