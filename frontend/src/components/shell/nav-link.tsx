"use client";

import { LogOut, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useId } from "react";

import { Badge } from "@/components/ui/badge";
import { clearStartRecord } from "@/lib/start-record";
import { cn } from "@/lib/utils";

import type { CountKey } from "./use-nav-counts";

/*
 * An entry is a tab in the mobile bar (icon over label), the same in the rail (768 to 1023 px),
 * and a row in the side bar from 1024 px. The side bar's current entry is marked by the moving
 * indicator behind it, the mobile bar's by the pill around its icon.
 */
export const entryClass =
  "relative z-10 flex min-h-14 w-full flex-col items-center justify-center gap-1 rounded-lg px-0 text-xs text-sidebar-foreground transition-colors duration-(--motion-fast) ease-standard outline-none focus-visible:ring-3 focus-visible:ring-ring/50 lg:h-11 lg:min-h-0 lg:flex-row lg:justify-start lg:gap-3 lg:px-3 lg:text-[15px]";
const entryHover = "md:hover:bg-sidebar-accent";

/** A row in the user menu and the "More" sheet. */
const rowClass =
  "flex h-11 w-full items-center gap-3 rounded-lg px-3 text-[15px] text-popover-foreground transition-colors duration-(--motion-fast) ease-standard outline-none hover:bg-accent hover:text-accent-foreground focus-visible:ring-3 focus-visible:ring-ring/50";

/** The count's words for screen readers, referenced by `aria-describedby`; the digit is shown. */
function useCount(countKey: CountKey | undefined, count: number | undefined) {
  const t = useTranslations("shell.counts");
  const id = useId();
  if (!countKey || !count) return null;
  return {
    id,
    description: (
      <span id={id} hidden>
        {t(countKey, { count })}
      </span>
    ),
  };
}

function CountBadge({
  count,
  className,
}: {
  count: number;
  className?: string;
}) {
  return (
    <Badge
      variant="default"
      aria-hidden
      className={cn("min-w-5 justify-center px-1.5", className)}
    >
      {count}
    </Badge>
  );
}

export function NavLink({
  href,
  icon: Icon,
  label,
  current,
  countKey,
  count,
}: {
  href: string;
  icon: LucideIcon;
  label: string;
  current: boolean;
  countKey?: CountKey;
  count?: number;
}) {
  const counted = useCount(countKey, count);
  return (
    <>
      <Link
        href={href}
        aria-current={current ? "page" : undefined}
        aria-describedby={counted?.id}
        className={cn(
          entryClass,
          current ? "font-semibold text-foreground" : entryHover,
        )}
      >
        {/* The current entry's icon on a brand-tinted ground: a pill on a phone and in the rail, a
            rounded square in the side bar (ADR-0032's card head). */}
        <span
          className={cn(
            "flex h-7 w-12 shrink-0 items-center justify-center rounded-full transition-colors duration-(--motion-base) ease-standard lg:size-8 lg:rounded-lg",
            current && "bg-brand-subtle text-brand-subtle-foreground",
          )}
        >
          <Icon aria-hidden size={20} strokeWidth={1.7} />
        </span>
        <span className="text-center leading-tight lg:text-left">{label}</span>
        {counted && (
          <CountBadge
            count={count!}
            className="absolute top-1 left-[calc(50%+0.4rem)] lg:static lg:ml-auto"
          />
        )}
      </Link>
      {counted?.description}
    </>
  );
}

export function RowLink({
  href,
  icon: Icon,
  label,
  current,
  countKey,
  count,
  onClick,
}: {
  href: string;
  icon: LucideIcon;
  label: string;
  current: boolean;
  countKey?: CountKey;
  count?: number;
  onClick?: () => void;
}) {
  const counted = useCount(countKey, count);
  return (
    <>
      <Link
        href={href}
        aria-current={current ? "page" : undefined}
        aria-describedby={counted?.id}
        onClick={onClick}
        className={cn(
          rowClass,
          current &&
            "bg-brand-subtle font-semibold text-brand-subtle-foreground hover:bg-brand-subtle hover:text-brand-subtle-foreground",
        )}
      >
        <Icon aria-hidden size={20} strokeWidth={1.7} />
        {label}
        {counted && <CountBadge count={count!} className="ml-auto" />}
      </Link>
      {counted?.description}
    </>
  );
}

/**
 * A form POST, so the logout route can check the Origin (ADR-0026). The guided start's record goes
 * with the session, so the next user of this browser gets their own moments.
 */
export function SignOut({ className }: { className?: string }) {
  const t = useTranslations("auth");
  return (
    <form action="/auth/logout" method="post" onSubmit={clearStartRecord}>
      <button type="submit" className={cn(rowClass, className)}>
        <LogOut aria-hidden size={20} strokeWidth={1.7} />
        {t("signOut")}
      </button>
    </form>
  );
}
