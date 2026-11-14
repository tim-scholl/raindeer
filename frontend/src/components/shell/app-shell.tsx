"use client";

import { Ellipsis } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname } from "next/navigation";
import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

import { Logo, LogoMark } from "./logo";
import { accountItems, isCurrent, navItems } from "./nav-items";
import { entryClass, NavLink, RowLink } from "./nav-link";
import { counted, useNavCounts, type NavCounts } from "./use-nav-counts";
import { AccountSection, UserMenu } from "./user-menu";

/*
 * Below 768 px: a top bar with the logo, the mobile bar at the foot and "More" as a sheet.
 * 768 to 1023 px: an icon rail. From 1024 px: the side bar with the wordmark. One <nav> in every
 * layout, so the skip link, the focus order and `aria-current` work the same throughout.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const t = useTranslations("shell");
  const pathname = usePathname();
  const counts = useNavCounts();
  const { list, indicator } = useIndicator(pathname);

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[5.5rem_minmax(0,1fr)] lg:grid-cols-[15.5rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only rounded-lg bg-card px-4 py-3 font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50"
      >
        {t("skipToContent")}
      </a>
      {/* Translucent bars over the content (ADR-0032): the top one holds the logo only. */}
      <header className="surface-bar sticky top-0 z-30 flex h-14 items-center border-b border-border px-4 md:hidden">
        <Logo />
      </header>
      <nav
        aria-label={t("navLabel")}
        className="fixed inset-x-0 bottom-0 z-40 border-t border-border pb-[env(safe-area-inset-bottom)] max-md:surface-float md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:border-t-0 md:border-r md:bg-sidebar md:px-2 md:py-5 lg:px-4 lg:py-7"
      >
        <div className="flex flex-col items-center gap-1.5 pb-6 max-md:hidden lg:items-start lg:px-3 lg:pb-7">
          <LogoMark title="rAIndeer" className="lg:hidden" />
          <Logo className="max-lg:hidden" />
          <span className="text-[13px] text-muted-foreground max-lg:hidden">
            {t("tagline")}
          </span>
        </div>
        <div ref={list} className="relative md:flex-1">
          <div
            ref={indicator}
            aria-hidden
            className="pointer-events-none absolute top-0 left-0 rounded-lg bg-card opacity-0 shadow-xs ease-standard max-md:hidden data-ready:transition-[transform,width,height] data-ready:duration-(--motion-base)"
          >
            <span className="absolute inset-y-2.5 left-1 w-1 rounded-full bg-brand max-lg:hidden" />
          </div>
          <ul className="flex px-1 pt-1 md:flex-col md:gap-1 md:p-0">
            {navItems.map((item) => (
              <li
                key={item.key}
                className={cn(
                  "min-w-0 flex-1 md:flex-none",
                  item.secondary && "max-md:hidden",
                )}
              >
                <NavLink
                  href={item.href}
                  icon={item.icon}
                  label={t(`nav.${item.key}`)}
                  current={isCurrent(pathname, item.href)}
                  countKey={counted(item.key) ? item.key : undefined}
                  count={counted(item.key) ? counts[item.key] : undefined}
                />
              </li>
            ))}
            <li className="min-w-0 flex-1 md:hidden">
              <More counts={counts} />
            </li>
          </ul>
        </div>
        <div className="border-t border-border pt-3 max-md:hidden">
          <UserMenu />
        </div>
      </nav>
      {/* A page whose header is a band (PageHeader `band`) gets the brand glow behind the top of the
          content area, where it fades out on its own (ADR-0032). */}
      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 px-4 pt-6 pb-28 has-data-band:glow-header md:px-10 md:py-10 lg:px-14"
      >
        {children}
      </main>
    </div>
  );
}

/**
 * Places the side bar's indicator behind the current entry and moves it there on navigation.
 * Written to the element's style rather than state: it is measured layout, not render output.
 * Reduced motion keeps only opacity transitions (reduced-motion.css), so then it jumps.
 */
function useIndicator(pathname: string) {
  const list = useRef<HTMLDivElement>(null);
  const indicator = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const container = list.current;
    const mark = indicator.current;
    if (!container || !mark) return;
    const place = () => {
      const current = container.querySelector<HTMLElement>(
        '[aria-current="page"]',
      );
      if (!current) {
        // Unanimated again, so it doesn't slide in from here on the next page.
        delete mark.dataset.ready;
        mark.style.opacity = "0";
        return;
      }
      mark.style.transform = `translate(${current.offsetLeft}px, ${current.offsetTop}px)`;
      mark.style.width = `${current.offsetWidth}px`;
      mark.style.height = `${current.offsetHeight}px`;
      mark.style.opacity = "1";
    };
    place();
    // Animated only after the first placement, so a page load doesn't slide it in.
    const frame = requestAnimationFrame(() => {
      if (mark.style.opacity === "1") mark.dataset.ready = "";
    });
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    observer?.observe(container);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [pathname]);
  return { list, indicator };
}

/** The mobile bar's last tab: the secondary entries and the account in a sheet from below. */
function More({ counts }: { counts: NavCounts }) {
  const t = useTranslations("shell");
  const tCounts = useTranslations("shell.counts");
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const descriptionId = useId();
  const secondary = navItems.filter((item) => item.secondary);
  const current = [...secondary, ...accountItems].some((item) =>
    isCurrent(pathname, item.href),
  );
  // The timeline's count is behind "More" on a phone, so the tab carries a mark and says so.
  const waiting = counts.timeline ?? 0;
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <button
          type="button"
          aria-describedby={waiting > 0 ? descriptionId : undefined}
          // The page's entry is inside the closed sheet: the tab says it holds the current page.
          aria-current={current ? "page" : undefined}
          className={cn(entryClass, current && "font-semibold text-foreground")}
        >
          <span
            className={cn(
              "relative flex h-7 w-12 items-center justify-center rounded-full",
              current && "bg-brand-subtle text-brand-subtle-foreground",
            )}
          >
            <Ellipsis aria-hidden size={22} strokeWidth={1.7} />
            {waiting > 0 && (
              <span
                aria-hidden
                className="absolute top-0.5 right-2 size-2 rounded-full bg-primary"
              />
            )}
          </span>
          {t("more")}
        </button>
      </SheetTrigger>
      {waiting > 0 && (
        <span id={descriptionId} hidden>
          {tCounts("timeline", { count: waiting })}
        </span>
      )}
      <SheetContent
        side="bottom"
        closeLabel={t("close")}
        aria-describedby={undefined}
        className="max-h-[85dvh] gap-1 overflow-y-auto rounded-t-2xl px-2 pb-[calc(env(safe-area-inset-bottom)+0.5rem)]"
      >
        {/* Sticky without a z-index: the close button, later in the DOM, stays on top of it. */}
        <SheetHeader className="surface-bar sticky top-0 px-3 pb-2">
          <SheetTitle>{t("more")}</SheetTitle>
        </SheetHeader>
        <ul className="flex flex-col gap-0.5">
          {secondary.map((item) => (
            <li key={item.key}>
              <RowLink
                href={item.href}
                icon={item.icon}
                label={t(`nav.${item.key}`)}
                current={isCurrent(pathname, item.href)}
                countKey={counted(item.key) ? item.key : undefined}
                count={counted(item.key) ? counts[item.key] : undefined}
                onClick={() => setOpen(false)}
              />
            </li>
          ))}
        </ul>
        <AccountSection onNavigate={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  );
}
