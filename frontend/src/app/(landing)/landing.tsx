import {
  BookOpenText,
  CalendarDays,
  FileText,
  PenLine,
  ShieldCheck,
  Split,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";

import { Logo, LogoMark } from "@/components/shell/logo";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { StepCircle } from "@/components/ui/step-circle";
import { cn } from "@/lib/utils";

import { Examples } from "./examples";
import { LanguageSwitch } from "./language-switch";

const features: {
  key: "reads" | "explains" | "deadlines" | "whatIf" | "drafts";
  icon: LucideIcon;
}[] = [
  { key: "reads", icon: FileText },
  { key: "explains", icon: BookOpenText },
  { key: "deadlines", icon: CalendarDays },
  { key: "whatIf", icon: Split },
  { key: "drafts", icon: PenLine },
];

const deal = ["reads", "neverSignsIn", "neverSends"] as const;
const steps = ["signIn", "questions", "documents"] as const;

/**
 * A plain link: the login route answers with a redirect to Keycloak (ADR-0026); with
 * `register=1` Keycloak shows its registration page first (ADR-0030).
 */
function AuthLink({
  action,
  className,
  hero = false,
  secondary = false,
}: {
  action: "signIn" | "createAccount";
  className?: string;
  hero?: boolean;
  secondary?: boolean;
}) {
  const t = useTranslations("landing");
  return (
    <a
      href={
        action === "createAccount" ? "/auth/login?register=1" : "/auth/login"
      }
      className={cn(
        buttonVariants({
          variant: secondary ? (hero ? "ghost" : "outline") : "default",
        }),
        hero &&
          (secondary
            ? heroGhost
            : "bg-hero-foreground text-(color:--hero-to) hover:bg-hero-foreground/90"),
        className,
      )}
    >
      {t(action)}
    </a>
  );
}

const heroGhost =
  "border-hero-muted-foreground/40 text-hero-foreground hover:bg-hero-foreground/10 hover:text-hero-foreground";

/**
 * The public landing page (ADR-0030): what rAIndeer does, pictured with example cards, the deal
 * and how it starts. It makes no API request. The hero enters with the logo's tips lighting
 * (ADR-0032's brand moment); the sections below rise as they scroll into view where the browser
 * supports it, and are simply there where it doesn't or with reduced motion.
 */
export function Landing() {
  const t = useTranslations("landing");
  const tDeal = useTranslations("auth.welcome.deal");
  return (
    <div className="mx-auto flex min-h-dvh max-w-6xl flex-col px-4 sm:px-6">
      <header className="flex flex-wrap items-center gap-3 py-4">
        <Logo className="me-auto" />
        <LanguageSwitch className="order-last sm:order-none" />
        <AuthLink action="signIn" />
      </header>

      <main className="flex flex-1 flex-col gap-16 pb-16 sm:gap-20">
        <section
          aria-labelledby="landing-title"
          className="surface-hero grid gap-10 rounded-3xl px-4 py-6 sm:p-10 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center lg:p-14"
        >
          <div className="motion-enter flex flex-col items-start gap-5">
            <LogoMark animated className="size-14" />
            <p className="type-eyebrow text-hero-muted-foreground">
              {t("hero.eyebrow")}
            </p>
            <h1 id="landing-title" className="type-display">
              {t("hero.title")}
            </h1>
            <p className="max-w-prose text-hero-muted-foreground">
              {t("hero.lead")}
            </p>
            <div className="flex flex-wrap gap-3">
              <AuthLink action="createAccount" hero />
              <AuthLink action="signIn" hero secondary />
              <a
                href="#how"
                className={cn(buttonVariants({ variant: "ghost" }), heroGhost)}
              >
                {t("hero.how")}
              </a>
            </div>
          </div>
          <Examples />
        </section>

        <section
          aria-labelledby="landing-features"
          className="motion-scroll flex flex-col gap-6"
        >
          <h2 id="landing-features" className="type-title">
            {t("features.title")}
          </h2>
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {features.map(({ key, icon }) => (
              <li key={key}>
                <Card className="h-full">
                  <CardHead
                    icon={icon}
                    title={t(`features.${key}.title`)}
                    level={3}
                  />
                  <CardContent>
                    <p className="text-muted-foreground">
                      {t(`features.${key}.body`)}
                    </p>
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
        </section>

        <section
          aria-labelledby="landing-deal"
          className="motion-scroll grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]"
        >
          <div className="flex flex-col gap-2">
            <h2 id="landing-deal" className="type-title">
              {t("deal.title")}
            </h2>
            <p className="text-muted-foreground">{t("deal.lead")}</p>
          </div>
          <ul className="flex flex-col gap-3">
            {deal.map((key) => (
              <li
                key={key}
                className="flex items-center gap-3 rounded-2xl border border-border bg-card p-card"
              >
                <IconTile icon={ShieldCheck} tone="success" size="sm" />
                <span>{tDeal(key)}</span>
              </li>
            ))}
          </ul>
        </section>

        <section
          id="how"
          aria-labelledby="landing-start"
          className="motion-scroll flex scroll-mt-6 flex-col gap-6"
        >
          <h2 id="landing-start" className="type-title">
            {t("start.title")}
          </h2>
          <ol className="grid gap-4 md:grid-cols-3">
            {steps.map((key, index) => (
              <li key={key} className="flex gap-3">
                <StepCircle number={index + 1} state="next" />
                <div className="flex flex-col gap-1">
                  <h3 className="type-item">{t(`start.${key}.title`)}</h3>
                  <p className="text-muted-foreground">
                    {t(`start.${key}.body`)}
                  </p>
                </div>
              </li>
            ))}
          </ol>
          <div className="flex flex-wrap gap-3">
            <AuthLink action="createAccount" />
            <AuthLink action="signIn" secondary />
          </div>
        </section>
      </main>

      <footer className="flex flex-col gap-3 border-t border-border py-6 sm:flex-row sm:items-center sm:justify-between">
        <Logo />
        <p className="type-small text-muted-foreground">{t("footer.demo")}</p>
      </footer>
    </div>
  );
}
