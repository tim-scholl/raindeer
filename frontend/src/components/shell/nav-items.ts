import {
  CalendarDays,
  Coins,
  FileText,
  FolderOpen,
  House,
  PenLine,
  Settings,
  Split,
  type LucideIcon,
} from "lucide-react";

export type NavKey =
  | "now"
  | "benefits"
  | "timeline"
  | "documents"
  | "whatIf"
  | "drafts"
  | "yourFile"
  | "settings";

export type NavItem = {
  key: NavKey;
  href: string;
  icon: LucideIcon;
  /** Under "More" in the mobile bar, which has room for four entries. */
  secondary?: boolean;
};

/** The side bar's entries, and the mobile bar's with the secondary ones under "More". */
export const navItems: NavItem[] = [
  { key: "now", href: "/now", icon: House },
  { key: "benefits", href: "/benefits", icon: Coins, secondary: true },
  { key: "timeline", href: "/timeline", icon: CalendarDays, secondary: true },
  { key: "documents", href: "/documents", icon: FileText },
  { key: "whatIf", href: "/what-if", icon: Split },
  { key: "drafts", href: "/drafts", icon: PenLine },
];

/** In the user menu (and under "More" on a phone). */
export const accountItems: NavItem[] = [
  { key: "yourFile", href: "/your-file", icon: FolderOpen },
  { key: "settings", href: "/settings", icon: Settings },
];

export const isCurrent = (pathname: string, href: string) =>
  pathname === href || pathname.startsWith(`${href}/`);
