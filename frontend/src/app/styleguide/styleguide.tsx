"use client";

import {
  Bell,
  CalendarClock,
  FileText,
  LayoutGrid,
  List,
  Play,
  Plus,
  Upload,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { Logo, LogoMark, Wordmark } from "@/components/shell/logo";
import { navItems } from "@/components/shell/nav-items";
import { NavLink } from "@/components/shell/nav-link";
import { counted } from "@/components/shell/use-nav-counts";
import { AccountSection } from "@/components/shell/user-menu";
import { ThemeSwitch } from "@/components/shell/theme-switch";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Skeleton } from "@/components/ui/skeleton";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip } from "@/components/ui/status-chip";
import { cn } from "@/lib/utils";

type Look = { theme: "light" | "dark"; name: string };

const LIGHT: Look = { theme: "light", name: "Light" };
const DARK: Look = { theme: "dark", name: "Dark" };

/** A region in one theme, whatever the page's own theme. */
function Panel({ look, children }: { look: Look; children: ReactNode }) {
  return (
    <section
      aria-label={look.name}
      data-theme={look.theme}
      className="flex min-w-0 flex-col gap-4 rounded-2xl border border-border bg-background p-5 text-foreground sm:p-6"
    >
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        {look.name}
      </p>
      {children}
    </section>
  );
}

/** The same content in the light and the dark theme, side by side. */
function Both({ children }: { children: ReactNode }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel look={LIGHT}>{children}</Panel>
      <Panel look={DARK}>{children}</Panel>
    </div>
  );
}

function Section({
  id,
  title,
  note,
  children,
}: {
  id: string;
  title: string;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2
          id={id}
          className="font-heading text-2xl font-medium tracking-tight"
        >
          {title}
        </h2>
        {note && (
          <p className="max-w-prose text-sm text-muted-foreground">{note}</p>
        )}
      </div>
      {children}
    </section>
  );
}

/** A screen in miniature: what a ground looks like with the app on it. TEST values. */
function ScreenSample() {
  return (
    <div className="flex min-w-0 overflow-hidden rounded-xl border border-border">
      <div className="hidden w-36 shrink-0 flex-col gap-1 bg-sidebar p-3 text-sm sm:flex">
        <Logo className="pb-3 [&_svg]:size-6 [&>span:last-child]:text-lg" />
        <span className="rounded-md bg-sidebar-accent px-2 py-1.5 font-medium">
          Now
        </span>
        <span className="px-2 py-1.5 text-muted-foreground">Documents</span>
        <span className="px-2 py-1.5 text-muted-foreground">Timeline</span>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-4 bg-background p-4">
        <div className="flex flex-col gap-1">
          <p className="font-heading text-2xl font-medium tracking-tight">
            Now
          </p>
          <p className="text-sm text-muted-foreground">
            What needs you this week.
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <StatTile
            label="Open deadlines"
            value="2"
            hint="The next in 6 days"
          />
          <StatTile
            label="Housing allowance"
            value={"312,40\u00a0€"}
            hint="Per month, TEST"
          />
        </div>
        <Card>
          <CardHeader>
            <CardTitle level={3}>Appeal the decision</CardTitle>
            <CardDescription>Kela, received 3 November</CardDescription>
          </CardHeader>
          <CardContent className="flex-row flex-wrap items-center justify-between">
            <StatusChip tone="warning">Due in 6 days</StatusChip>
            <Button size="sm">Open</Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

const swatches: { group: string; tokens: string[] }[] = [
  {
    group: "Grounds",
    tokens: [
      "background",
      "card",
      "popover",
      "muted",
      "secondary",
      "accent",
      "sidebar",
    ],
  },
  {
    group: "Text and lines",
    tokens: ["foreground", "muted-foreground", "border", "input", "ring"],
  },
  {
    group: "Brand",
    tokens: [
      "brand",
      "brand-foreground",
      "brand-subtle",
      "brand-subtle-foreground",
      "primary",
      "primary-foreground",
    ],
  },
  {
    group: "States",
    tokens: [
      "success",
      "success-foreground",
      "info",
      "info-foreground",
      "warning",
      "warning-foreground",
      "danger",
      "danger-foreground",
    ],
  },
  {
    group: "Charts",
    tokens: ["chart-1", "chart-2", "chart-3", "chart-4", "chart-5"],
  },
];

function Swatches() {
  return (
    <div className="flex flex-col gap-4">
      {swatches.map(({ group, tokens }) => (
        <div key={group} className="flex flex-col gap-2">
          <p className="text-sm font-medium">{group}</p>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-2">
            {tokens.map((token) => (
              <li key={token} className="flex items-center gap-2 text-xs">
                <span
                  aria-hidden
                  className="size-7 shrink-0 rounded-md border border-border"
                  style={{ background: `var(--${token})` }}
                />
                <code className="min-w-0 break-all">--{token}</code>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function ButtonsDemo() {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <Button>Primary</Button>
        <Button variant="outline">Outline</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="destructive">Delete</Button>
        <Button variant="link">Link</Button>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button pending>Saving</Button>
        <Button variant="outline" pending>
          Checking
        </Button>
        <Button disabled>Disabled</Button>
        <Button variant="outline" size="icon" aria-label="Add">
          <Plus />
        </Button>
      </div>
    </div>
  );
}

function ChipsDemo() {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <StatusChip tone="success">Paid</StatusChip>
        <StatusChip tone="info">Being read</StatusChip>
        <StatusChip tone="warning">Due in 6 days</StatusChip>
        <StatusChip tone="danger">Overdue</StatusChip>
        <StatusChip tone="neutral">Not supported yet</StatusChip>
      </div>
      <div className="flex flex-wrap gap-2">
        <Badge>3</Badge>
        <Badge variant="brand">New</Badge>
        <Badge variant="secondary">Draft</Badge>
        <Badge variant="outline">Kela</Badge>
      </div>
    </div>
  );
}

function CardsDemo() {
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <StatTile label="Documents" value="7" hint="2 waiting for review" />
        <StatTile label="Next deadline" value="17.11." hint="Appeal, Kela" />
      </div>
      <Card>
        <CardHeader>
          <CardTitle level={3}>A card</CardTitle>
          <CardDescription>
            A title, a line on what it is, content and actions.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm">
            Body text on a card, with a{" "}
            <a className="text-primary underline">link</a> in it.
          </p>
        </CardContent>
        <CardFooter>
          <Button size="sm">Act</Button>
          <Button size="sm" variant="ghost">
            Later
          </Button>
        </CardFooter>
      </Card>
      <Card interactive>
        <a
          href="#components"
          className="flex items-center gap-3 p-card outline-none"
        >
          <Bell aria-hidden className="size-5 text-primary" />
          <span className="flex flex-col">
            <span className="font-medium">An interactive card</span>
            <span className="text-sm text-muted-foreground">
              Lifts on hover and focus.
            </span>
          </span>
        </a>
      </Card>
    </div>
  );
}

function StatesDemo() {
  return (
    <div className="grid gap-3">
      <EmptyState
        level={3}
        icon={FileText}
        title="No documents yet"
        description="Upload a decision or a letter and rAIndeer reads it for you."
        action={
          <Button size="sm">
            <Upload /> Upload
          </Button>
        }
      />
      <div
        aria-busy
        className="flex flex-col gap-2 rounded-xl border border-border bg-card p-card"
      >
        <Skeleton className="h-5 w-2/5" />
        <Skeleton className="h-4 w-4/5" />
        <Skeleton className="h-4 w-3/5" />
      </div>
    </div>
  );
}

function ControlsDemo() {
  const [view, setView] = useState<"cards" | "list">("cards");
  const inputId = useId();
  return (
    <div className="flex flex-col gap-3">
      <SegmentedControl
        label="View"
        value={view}
        onValueChange={setView}
        options={[
          { value: "cards", label: "Cards", icon: LayoutGrid },
          { value: "list", label: "List", icon: List },
        ]}
      />
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor={inputId} className="text-muted-foreground">
          An input; its boundary is --input (3:1)
        </label>
        <input
          id={inputId}
          defaultValue="TEST"
          className="h-10 rounded-lg border border-input bg-card px-3"
        />
      </div>
    </div>
  );
}

// As Intl formats them: no-break spaces, so an amount never breaks across lines.
const amounts = [
  "312,40\u00a0€",
  "1\u00a0108,15\u00a0€",
  "86,00\u00a0€",
  "1\u00a0506,55\u00a0€",
];

function NumbersDemo() {
  return (
    <div className="flex flex-col gap-3 text-[15px]">
      <p>
        In running text, figures keep their natural widths: the housing
        allowance is 312,40 € a month from 1.11.2026, and 1 108,15 € was paid in
        October. (TEST)
      </p>
      <table className="w-full max-w-xs tabular-nums">
        <caption className="pb-1 text-left text-sm text-muted-foreground">
          In a column, tabular-nums lines the digits up
        </caption>
        <tbody>
          {amounts.map((amount, index) => (
            <tr key={amount} className="border-t border-border">
              <th scope="row" className="py-1.5 text-left font-normal">
                Month {index + 1}
              </th>
              <td className="py-1.5 text-right">{amount}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TypeDemo() {
  return (
    <div className="flex flex-col gap-2">
      <p className="font-heading text-4xl font-medium tracking-tight">
        Newsreader 36
      </p>
      <p className="font-heading text-3xl font-medium tracking-tight">
        Page title 30
      </p>
      <p className="font-heading text-xl font-medium tracking-tight">
        Card title 20
      </p>
      <p>Public Sans 16: body text, labels and values.</p>
      <p className="text-sm text-muted-foreground">
        Public Sans 14, muted: secondary lines.
      </p>
    </div>
  );
}

function MotionDemo() {
  const [shown, setShown] = useState(true);
  return (
    <div className="flex flex-col gap-3">
      <ul className="text-sm text-muted-foreground">
        <li>
          <code>--motion-fast</code> 120 ms: press, hover, a chip
        </li>
        <li>
          <code>--motion-base</code> 180 ms: a card&apos;s lift, a list entering
        </li>
        <li>
          <code>--motion-slow</code> 240 ms: a drawer or sheet
        </li>
        <li>With reduced motion, only opacity changes remain.</li>
      </ul>
      <Button
        variant="outline"
        className="w-fit"
        onClick={() => {
          setShown(false);
          requestAnimationFrame(() => setShown(true));
        }}
      >
        <Play /> Play the entrance
      </Button>
      {shown && (
        <Card className="animate-in duration-(--motion-base) ease-standard fade-in-0 slide-in-from-bottom-2">
          <CardContent className="flex-row items-center gap-3">
            <CalendarClock aria-hidden className="size-5 text-primary" />
            <span className="text-sm">
              A card entering: a fade and 8 px of travel.
            </span>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ShapesDemo() {
  return (
    <div className="flex flex-col gap-4 text-xs">
      <div className="flex flex-wrap items-end gap-3">
        {["shadow-xs", "shadow-md", "shadow-lg"].map((shadow) => (
          <span
            key={shadow}
            className={cn(
              "flex size-20 items-end rounded-xl bg-card p-2",
              shadow,
            )}
          >
            {shadow}
          </span>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        {[
          "rounded-md",
          "rounded-lg",
          "rounded-xl",
          "rounded-2xl",
          "rounded-full",
        ].map((radius) => (
          <span
            key={radius}
            className={cn(
              "flex h-14 w-20 items-end border border-input bg-muted p-2",
              radius,
            )}
          >
            {radius.replace("rounded-", "")}
          </span>
        ))}
      </div>
      <div className="flex flex-col gap-1">
        {[
          ["stack", "w-stack"],
          ["gutter", "w-gutter"],
          ["card", "w-card"],
          ["section", "w-section"],
          ["page", "w-page"],
        ].map(([name, width]) => (
          <span key={name} className="flex items-center gap-2">
            <span className={cn("h-3 rounded-sm bg-brand", width)} />
            <code>--spacing-{name}</code>
          </span>
        ))}
      </div>
    </div>
  );
}

function LogoDemo() {
  return (
    <div className="flex flex-col gap-4">
      <Both>
        <span className="inline-flex items-center gap-3">
          <LogoMark className="size-12" />
          <Wordmark className="text-4xl" />
        </span>
        <Logo />
        <p className="text-sm text-muted-foreground">
          The mark at 16, 24, 32 and 48 px, and the favicon at 16 and 32 px
        </p>
        <div className="flex items-end gap-4">
          {["size-4", "size-6", "size-8", "size-12"].map((size) => (
            <LogoMark key={size} className={size} />
          ))}
          {/* The served favicon, as a tab shows it. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/icons/icon.svg"
            alt="Favicon, 16 px"
            width={16}
            height={16}
          />
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/icons/icon.svg"
            alt="Favicon, 32 px"
            width={32}
            height={32}
          />
        </div>
      </Both>
    </div>
  );
}

// TEST counts, as the views would serve them.
const sampleCounts: Record<string, number> = {
  documents: 1,
  drafts: 2,
  timeline: 3,
};

/**
 * The shell's parts in one theme: the side bar's entries with the current one marked as the moving
 * indicator marks it, and the user menu's contents. The bar's layout follows the viewport (rail
 * from 768 px, side bar from 1024 px); the open popover and sheet are checked on Now.
 */
function ShellDemo() {
  const t = useTranslations("shell");
  return (
    <div className="flex flex-wrap items-start gap-4">
      <div className="flex w-60 flex-col gap-4 rounded-xl bg-sidebar p-3">
        <Logo className="px-3 pt-2" />
        <ul className="flex flex-col gap-1">
          {navItems.map((item) => (
            <li key={item.key} className="relative">
              {item.key === "documents" && (
                <span
                  aria-hidden
                  className="absolute inset-0 rounded-lg bg-card shadow-xs"
                >
                  <span className="absolute inset-y-2.5 left-1 w-1 rounded-full bg-brand" />
                </span>
              )}
              <NavLink
                href="#shell"
                icon={item.icon}
                label={t(`nav.${item.key}`)}
                current={item.key === "documents"}
                countKey={counted(item.key) ? item.key : undefined}
                count={sampleCounts[item.key]}
              />
            </li>
          ))}
        </ul>
      </div>
      <div className="flex w-max min-w-64 flex-col gap-1 rounded-xl border border-border bg-popover p-2 text-sm text-popover-foreground shadow-lg">
        <AccountSection onNavigate={() => {}} />
      </div>
    </div>
  );
}

export function Styleguide() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-12 px-gutter py-page sm:px-page">
      <PageHeader
        title="Components"
        description="The tokens and shared components of ADR-0031 in both themes: the reference for phase 10's screens. Development only."
        actions={<ThemeSwitch />}
      />

      <Section id="themes" title="Light and dark">
        <Both>
          <ScreenSample />
        </Both>
      </Section>

      <Section
        id="logo"
        title="Logo"
        note="The mark from docs/design/logo/: strokes in the theme's text colour, tips in --brand. The wordmark is live text in Inter, the AI in --wordmark-ai (owner, 2026-11-11)."
      >
        <LogoDemo />
      </Section>

      <Section
        id="shell"
        title="Shell"
        note="The side bar's entries with counts (TEST values) and the user menu (task 10.2)."
      >
        <Both>
          <ShellDemo />
        </Both>
      </Section>

      <Section id="colours" title="Colour tokens">
        <Both>
          <Swatches />
        </Both>
      </Section>

      <Section id="type" title="Type and numbers">
        <Both>
          <TypeDemo />
          <NumbersDemo />
        </Both>
      </Section>

      <Section id="components" title="Components">
        <Both>
          <ButtonsDemo />
          <ChipsDemo />
          <ControlsDemo />
        </Both>
        <Both>
          <CardsDemo />
        </Both>
        <Both>
          <StatesDemo />
        </Both>
      </Section>

      <Section id="shape" title="Elevation, radius, spacing">
        <Both>
          <ShapesDemo />
        </Both>
      </Section>

      <Section id="motion" title="Motion">
        <Both>
          <MotionDemo />
        </Both>
      </Section>
    </div>
  );
}
