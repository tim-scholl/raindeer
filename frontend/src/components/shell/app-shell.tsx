"use client";

import {
  CalendarDays,
  Coins,
  Ellipsis,
  FileText,
  FolderOpen,
  House,
  LogOut,
  PenLine,
  Settings,
  Split,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

type NavKey =
  | "now"
  | "benefits"
  | "timeline"
  | "documents"
  | "whatIf"
  | "drafts"
  | "yourFile"
  | "settings";

// `secondary` entries sit under "More" in the mobile bar, which has room for four (M_Now.dc.html).
const items: {
  key: NavKey;
  href: string;
  icon: LucideIcon;
  secondary?: boolean;
}[] = [
  { key: "now", href: "/now", icon: House },
  { key: "benefits", href: "/benefits", icon: Coins, secondary: true },
  { key: "timeline", href: "/timeline", icon: CalendarDays, secondary: true },
  { key: "documents", href: "/documents", icon: FileText },
  { key: "whatIf", href: "/what-if", icon: Split },
  { key: "drafts", href: "/drafts", icon: PenLine },
  { key: "yourFile", href: "/your-file", icon: FolderOpen, secondary: true },
  { key: "settings", href: "/settings", icon: Settings, secondary: true },
];

const isCurrent = (pathname: string, href: string) =>
  pathname === href || pathname.startsWith(`${href}/`);

/** Navigation as in Main.dc.html (desktop side bar) and M_Now.dc.html (mobile bottom bar). */
export function AppShell({ children }: { children: ReactNode }) {
  const t = useTranslations("shell");
  const tAuth = useTranslations("auth");
  const pathname = usePathname();
  const [moreOpen, setMoreOpen] = useState(false);
  const moreCurrent = items.some(
    (item) => item.secondary && isCurrent(pathname, item.href),
  );

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[240px_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only rounded-lg bg-card px-4 py-3 font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50"
      >
        {t("skipToContent")}
      </a>
      <nav
        aria-label={t("navLabel")}
        className="fixed inset-x-0 bottom-0 z-40 flex flex-col border-t border-border bg-card pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:h-dvh md:border-t-0 md:border-r md:bg-sidebar md:px-4 md:py-7"
      >
        <div className="flex flex-col gap-0.5 px-3 pb-7 max-md:hidden">
          <span className="font-heading text-3xl font-medium tracking-tight">
            rAIndeer
          </span>
          <span className="text-[13px] text-muted-foreground">
            {t("tagline")}
          </span>
        </div>
        <ul className="flex px-2 pt-1 md:flex-1 md:flex-col md:gap-1 md:p-0">
          {items.map((item) => (
            <li
              key={item.key}
              className={cn(
                "flex-1 md:flex-none",
                item.secondary && "max-md:hidden",
                item.key === "yourFile" &&
                  "md:mt-auto md:border-t md:border-border md:pt-4",
              )}
            >
              <NavLink
                href={item.href}
                icon={item.icon}
                label={t(`nav.${item.key}`)}
                current={isCurrent(pathname, item.href)}
              />
            </li>
          ))}
          <li className="max-md:hidden">
            <SignOut label={tAuth("signOut")} className={barClass} />
          </li>
          <li className="flex-1 md:hidden">
            <button
              type="button"
              aria-expanded={moreOpen}
              aria-controls={moreOpen ? "nav-more" : undefined}
              onClick={() => setMoreOpen((open) => !open)}
              className={cn(
                barClass,
                "w-full",
                moreCurrent && "font-semibold text-primary",
              )}
            >
              <Ellipsis aria-hidden size={22} strokeWidth={1.7} />
              {t("more")}
            </button>
          </li>
        </ul>
        {/* After the bar in the DOM, so Tab reaches it from "More"; shown above the bar. */}
        {moreOpen && (
          <ul
            id="nav-more"
            className="order-first flex flex-col gap-1 border-b border-border p-2 md:hidden"
          >
            {items
              .filter((item) => item.secondary)
              .map((item) => (
                <li key={item.key}>
                  <NavLink
                    href={item.href}
                    icon={item.icon}
                    label={t(`nav.${item.key}`)}
                    current={isCurrent(pathname, item.href)}
                    layout="row"
                    onClick={() => setMoreOpen(false)}
                  />
                </li>
              ))}
            <li>
              <SignOut label={tAuth("signOut")} className={rowClass} />
            </li>
          </ul>
        )}
      </nav>
      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 px-4 pt-6 pb-28 md:px-14 md:py-10"
      >
        {children}
      </main>
    </div>
  );
}

// Mobile: a tab in the bottom bar; desktop: a row in the side bar.
const barClass =
  "flex min-h-14 flex-col items-center justify-center gap-1 rounded-lg text-xs text-sidebar-foreground md:h-11 md:min-h-0 md:flex-row md:justify-start md:gap-3 md:px-3 md:text-[15px] md:hover:bg-sidebar-accent md:hover:text-sidebar-accent-foreground";
// A row in the mobile "More" list.
const rowClass =
  "flex h-11 items-center gap-3 rounded-lg px-3 text-[15px] text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground";

function NavLink({
  href,
  icon: Icon,
  label,
  current,
  layout,
  onClick,
}: {
  href: string;
  icon: LucideIcon;
  label: string;
  current: boolean;
  layout?: "row";
  onClick?: () => void;
}) {
  return (
    <Link
      href={href}
      aria-current={current ? "page" : undefined}
      onClick={onClick}
      className={cn(
        layout === "row" ? rowClass : barClass,
        current &&
          "font-semibold text-foreground max-md:text-primary md:bg-card md:shadow-[inset_0_0_0_1px_var(--border)]",
      )}
    >
      <Icon aria-hidden size={20} strokeWidth={1.7} />
      {label}
    </Link>
  );
}

// A form POST, so the logout route can check the Origin (ADR-0026).
function SignOut({ label, className }: { label: string; className: string }) {
  return (
    <form action="/auth/logout" method="post">
      <button type="submit" className={cn(className, "w-full")}>
        <LogOut aria-hidden size={20} strokeWidth={1.7} />
        {label}
      </button>
    </form>
  );
}
