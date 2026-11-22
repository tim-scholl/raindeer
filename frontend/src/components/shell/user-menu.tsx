"use client";

import { ChevronsUpDown, CircleUserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname } from "next/navigation";
import { useState } from "react";

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useAccount } from "@/lib/session/account-provider";
import { cn } from "@/lib/utils";

import { accountItems, isCurrent } from "./nav-items";
import { entryClass, RowLink, SignOut } from "./nav-link";
import { ThemeSwitch } from "./theme-switch";

/**
 * Who is signed in, then Your file, Settings, the theme and sign out; the same in the user menu
 * and the "More" sheet.
 */
export function AccountSection({ onNavigate }: { onNavigate: () => void }) {
  const t = useTranslations("shell");
  const pathname = usePathname();
  const account = useAccount();
  return (
    <>
      {account && (
        <div className="mb-1 flex flex-col border-b border-border px-3 pt-1 pb-3">
          <span className="text-xs text-muted-foreground">
            {t("signedInAs")}
          </span>
          <span className="font-medium">{account.name}</span>
          {account.email && (
            <span className="text-sm break-all text-muted-foreground">
              {account.email}
            </span>
          )}
        </div>
      )}
      <ul className="flex flex-col gap-0.5">
        {accountItems.map((item) => (
          <li key={item.key}>
            <RowLink
              href={item.href}
              icon={item.icon}
              label={t(`nav.${item.key}`)}
              current={isCurrent(pathname, item.href)}
              onClick={onNavigate}
            />
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-2 border-t border-border px-1 pt-3 pb-2">
        {/* The radio group is named by its own label; this is the visible caption. */}
        <span
          aria-hidden
          className="px-2 text-xs font-medium text-muted-foreground"
        >
          {t("theme.label")}
        </span>
        <ThemeSwitch />
      </div>
      <div className="border-t border-border pt-1">
        <SignOut />
      </div>
    </>
  );
}

/**
 * The foot of the side bar, in place of the bare sign-out. A popover, not a menu: the theme switch
 * is a radio group, which a menu's arrow-key handling would take over. The trigger shows the
 * signed-in first name from the access token (task L.2), or "Account" when it carries none.
 */
export function UserMenu() {
  const t = useTranslations("shell");
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const account = useAccount();
  const current = accountItems.some((item) => isCurrent(pathname, item.href));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          // Your file or Settings is open: their links are inside the closed menu.
          aria-current={current ? "page" : undefined}
          // "Account, Aino": the visible first name stays part of the button's name.
          aria-label={
            account ? `${t("account")}, ${account.givenName}` : undefined
          }
          className={cn(
            entryClass,
            "md:hover:bg-sidebar-accent",
            current && "font-semibold text-foreground lg:bg-card lg:shadow-xs",
          )}
        >
          <span className="flex h-7 w-12 shrink-0 items-center justify-center rounded-full lg:size-8 lg:bg-secondary lg:text-secondary-foreground">
            <CircleUserRound aria-hidden size={20} strokeWidth={1.7} />
          </span>
          <span className="min-w-0 truncate text-center leading-tight max-lg:max-w-full lg:text-left">
            {account ? account.givenName : t("account")}
          </span>
          <ChevronsUpDown
            aria-hidden
            size={16}
            strokeWidth={1.7}
            className="ml-auto text-muted-foreground max-lg:hidden"
          />
        </button>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        aria-label={t("account")}
        className="w-max max-w-[calc(100vw-2rem)] min-w-64"
      >
        <AccountSection onNavigate={() => setOpen(false)} />
      </PopoverContent>
    </Popover>
  );
}
