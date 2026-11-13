"use client";

import { Bell, FileText, LayoutGrid, List, Plus, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { Claims } from "@/components/objects/claims";
import { Logo, LogoMark, Wordmark } from "@/components/shell/logo";
import { navItems } from "@/components/shell/nav-items";
import { NavLink } from "@/components/shell/nav-link";
import { counted } from "@/components/shell/use-nav-counts";
import { AccountSection, UserMenu } from "@/components/shell/user-menu";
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
import { FilterChips } from "@/components/ui/filter-chips";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Skeleton } from "@/components/ui/skeleton";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip } from "@/components/ui/status-chip";
import type { Locale } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { Both, Section } from "./parts";
import {
  FloatDemo,
  GlowDemo,
  HoverDemo,
  MotionUtilitiesDemo,
  SurfacesDemo,
  TypeScaleDemo,
  TypeSpecimen,
  type Specimen,
} from "./refresh";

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
          <p className="type-title">Now</p>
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

// TEST values: every origin on a value in running text, a section and a catalog entry cited.
const claimsSample: components["schemas"]["ClaimView"][] = (
  [
    ["document", { type: "money", value: { cents: 41200, currency: "EUR" } }],
    ["calculated", { type: "date", value: "2026-10-23" }],
    ["estimated", { type: "money", value: { cents: 43400, currency: "EUR" } }],
    ["user", { type: "integer", value: 2 }],
    // Not a period: Node and the browser format a date range with different spaces, and this
    // page is rendered on the server (a hydration mismatch); the app's values load on the client.
    ["unknown", { type: "date", value: "2026-09-01" }],
  ] as const
).map(([provenance, value], index) => ({
  kind: index === 0 ? "legal" : "catalog",
  parts: [
    { type: "text", text: `TEST value ${"ABCDE"[index]}: ` },
    { type: "slot", slot: "x.y", ref: null, value, unit: null, provenance },
    { type: "text", text: "." },
  ],
  citations:
    index === 0
      ? [
          {
            type: "section_version",
            citation_id: "00000000-0000-7000-8000-000000000001",
            section_version_id: "00000000-0000-7000-8000-000000000002",
            statute_id: "938/2014",
            section_key: "17",
            label: "17 §",
            heading: "Asumistuen määrä",
            language: "fin",
            as_of: "2026-09-01",
          },
        ]
      : [{ type: "catalog", entry: "referral.kela_service" }],
}));

function ClaimsDemo() {
  return (
    <Card className="p-card">
      <Claims claims={claimsSample} />
    </Card>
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
        <Badge variant="count">9</Badge>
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
  const [kind, setKind] = useState("all");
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
      <FilterChips
        label="Show documents"
        value={kind}
        onValueChange={setKind}
        options={[
          { value: "all", label: "All", count: 9 },
          { value: "letters", label: "Decisions and letters", count: 4 },
          { value: "income", label: "Income", count: 3 },
          { value: "housing", label: "Housing", count: 1 },
          { value: "expenses", label: "Expenses", count: 1 },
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

function MotionTokens() {
  return (
    <ul className="text-sm text-muted-foreground">
      <li>
        <code>--motion-fast</code> 120 ms: press, hover, a chip
      </li>
      <li>
        <code>--motion-base</code> 180 ms: a card&apos;s lift, a toggle
      </li>
      <li>
        <code>--motion-slow</code> 240 ms: a drawer or sheet, a page arriving
      </li>
      <li>
        <code>--motion-slower</code> 400 ms with <code>ease-enter</code>: what
        enters or moves
      </li>
      <li>With reduced motion, only opacity changes remain.</li>
    </ul>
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
        {/* The side bar's foot: the user menu's trigger (task 10.15). */}
        <div className="border-t border-border pt-3">
          <UserMenu />
        </div>
      </div>
      <div className="flex w-max min-w-64 flex-col gap-1 rounded-xl border border-border bg-popover p-2 text-sm text-popover-foreground shadow-lg">
        <AccountSection onNavigate={() => {}} />
      </div>
    </div>
  );
}

export function Styleguide({
  specimens,
}: {
  specimens: Record<Locale, Specimen>;
}) {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-12 px-gutter py-page sm:px-page">
      <PageHeader
        title="Components"
        description="The tokens and shared components of ADR-0031 and ADR-0032 in both themes: the reference for phase 10's screens. Development only."
        actions={<ThemeSwitch />}
      />

      <Section
        id="typeface"
        title="Typeface"
        note="Manrope for headings and display figures over Inter for everything else (ADR-0032; owner, 2026-11-12), on Now's own texts with an amount and dates (TEST values)."
      >
        <Both>
          <TypeSpecimen specimens={specimens} />
        </Both>
      </Section>

      <Section
        id="depth"
        title="Depth"
        note="Three treatments beyond the shadow steps (ADR-0032). Text on each passes the contrast rule at the weakest point of what can be behind it (design-tokens.test.ts)."
      >
        <Both>
          <GlowDemo tagline={specimens.fi.tagline} />
        </Both>
        <Both>
          <FloatDemo />
        </Both>
        <Both>
          <HoverDemo />
        </Both>
      </Section>

      <Section
        id="motion"
        title="Motion"
        note="The motion utilities, each with a replay control, and the two pages that show a navigation with React's ViewTransition."
      >
        <Both>
          <MotionTokens />
          <MotionUtilitiesDemo />
        </Both>
      </Section>

      <Section
        id="surfaces"
        title="Surfaces"
        note="The card's head, the highlighted card, step circles and the stat tile's display figure (ADR-0032)."
      >
        <Both>
          <SurfacesDemo />
        </Both>
      </Section>

      <Section
        id="claims"
        title="Values and sources in text"
        note="A value's origin on the value, an underline style and an icon each, named for screen readers; a numbered mark after each sentence; the sources once at the foot and one legend (ADR-0031, task 10.5)."
      >
        <Both>
          <ClaimsDemo />
        </Both>
      </Section>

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
        note="The side bar's entries with counts (TEST values), the user menu's trigger and its contents (tasks 10.2, 10.15)."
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

      <Section
        id="type"
        title="Type scale and numbers"
        note="Seven steps; a screen sets its headings and figures with these and writes no size of its own."
      >
        <Both>
          <TypeScaleDemo />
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
    </div>
  );
}
