"use client";

import {
  ArrowRight,
  CalendarClock,
  FileText,
  ListChecks,
  Play,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { Logo, LogoMark } from "@/components/shell/logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import { LeavingList } from "@/components/ui/leaving-list";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip } from "@/components/ui/status-chip";
import { StepCircle } from "@/components/ui/step-circle";
import { locales, type Locale } from "@/i18n/locale";
import { cn } from "@/lib/utils";

import { Variant } from "./parts";

/** Now's own texts with an amount and dates in one language (page.tsx). TEST values. */
export type Specimen = {
  today: string;
  title: string;
  expectedLabel: string;
  expectedNote: string;
  amount: string;
  deadlinesLabel: string;
  next: string;
  due: string;
  startTitle: string;
  startProgress: string;
  startIntro: string;
  stepTitle: string;
  stepBody: string;
  stepStatus: string;
  action: string;
  tagline: string;
};

/** The top of Now in miniature, in the page's language. */
function NowSpecimen({ specimen: s }: { specimen: Specimen }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <span className="type-eyebrow text-muted-foreground">{s.today}</span>
        <p className="type-title">{s.title}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <StatTile
          label={s.expectedLabel}
          value={s.amount}
          hint={s.expectedNote}
          icon={Wallet}
          tone="brand"
        />
        <StatTile
          label={s.deadlinesLabel}
          value="2"
          hint={
            <>
              {s.next}
              <br />
              {s.due}
            </>
          }
          icon={CalendarClock}
        />
      </div>
      <Card>
        <CardHead
          icon={ListChecks}
          eyebrow={s.startProgress}
          title={s.startTitle}
          level={3}
        />
        <CardContent>
          <p className="type-small text-muted-foreground">{s.startIntro}</p>
          <div className="flex gap-3">
            <StepCircle number={2} state="next" />
            <div className="flex min-w-0 flex-col gap-1">
              <p className="type-item">{s.stepTitle}</p>
              <p className="type-small text-muted-foreground">{s.stepBody}</p>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

/**
 * The typeface on the app's own texts (ADR-0032: Manrope for headings and figures over Inter):
 * the top of Now in the chosen language, then its title, a date and an amount in fi, sv and en,
 * and the glyphs a Finnish and Swedish text needs.
 */
export function TypeSpecimen({
  specimens,
}: {
  specimens: Record<Locale, Specimen>;
}) {
  const [lang, setLang] = useState<Locale>("fi");
  return (
    <div className="flex flex-col gap-4">
      <SegmentedControl
        label="Language of the sample"
        value={lang}
        onValueChange={setLang}
        options={locales.map((locale) => ({ value: locale, label: locale }))}
      />
      <NowSpecimen specimen={specimens[lang]} />
      <div className="flex flex-col gap-1 border-t border-border pt-3">
        {locales.map((locale) => (
          <p key={locale} lang={locale} className="type-section">
            {specimens[locale].title}
            <span className="type-small text-muted-foreground">
              {" "}
              · {specimens[locale].today} · {specimens[locale].amount}
            </span>
          </p>
        ))}
        <p className="type-display">ä ö å Ä Ö Å € 0123456789</p>
        <p className="type-body">ä ö å Ä Ö Å € 0123456789</p>
      </div>
    </div>
  );
}

const scale: { utility: string; use: string; sample: string }[] = [
  {
    utility: "type-display",
    use: "a headline figure, a hero's title",
    sample: "1 506,55 €",
  },
  { utility: "type-title", use: "a page's h1", sample: "Your situation now" },
  {
    utility: "type-section",
    use: "a section's or a card's heading",
    sample: "Needs your attention",
  },
  {
    utility: "type-item",
    use: "a row's heading",
    sample: "Kela decision, housing allowance",
  },
  {
    utility: "type-body",
    use: "text, labels and values",
    sample: "The housing allowance is 312,40 € a month from 1.11.2026.",
  },
  {
    utility: "type-small",
    use: "secondary lines",
    sample: "Received 3 November 2026",
  },
  {
    utility: "type-eyebrow",
    use: "a tracked label above a title",
    sample: "11 November 2026",
  },
];

/** The scale's seven steps, each with its utility. TEST values. */
export function TypeScaleDemo() {
  return (
    <dl className="flex flex-col gap-4">
      {scale.map(({ utility, use, sample }) => (
        <div key={utility} className="flex flex-col gap-0.5">
          <dt className="text-xs text-muted-foreground">
            <code>{utility}</code>: {use}
          </dt>
          <dd className={utility}>{sample}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The card's head, the highlighted card, step circles and the stat tile's figure. TEST values. */
export function SurfacesDemo() {
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <StatTile
          label="Expected each month"
          value={"1 506,55 €"}
          hint="Your paid benefits together"
          icon={Wallet}
          tone="brand"
        />
        <StatTile
          label="Open deadlines"
          value="2"
          hint="The next in 6 days"
          icon={CalendarClock}
          highlighted
        />
      </div>
      <Card>
        <CardHead
          icon={FileText}
          eyebrow="Kela · 3 November"
          title="A card with a head"
          level={3}
          aside={<a className="text-primary underline">All</a>}
        />
        <CardContent>
          <p className="type-small text-muted-foreground">
            An icon on a tinted square, a tracked line, the title, and what
            stands beside it.
          </p>
        </CardContent>
      </Card>
      <Card highlighted>
        <CardHead
          icon={ListChecks}
          eyebrow="1 of 3 done"
          title="The highlighted card"
          level={3}
        />
        <CardContent>
          <ol className="flex flex-col gap-3">
            {(
              [
                ["done", "Tell us about your situation", "success", "Done"],
                ["next", "Add your first document", "info", "Next"],
                ["later", "Check what was read", "neutral", "Later"],
              ] as const
            ).map(([state, title, tone, word], index) => (
              <li key={state} className="flex items-center gap-3">
                <StepCircle number={index + 1} state={state} />
                <span className="type-item min-w-0 flex-1">{title}</span>
                <StatusChip tone={tone}>{word}</StatusChip>
              </li>
            ))}
          </ol>
          <Button className="self-start">
            Add a document <ArrowRight />
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

/** A page's header band with the glow behind it, as Now's. TEST values. */
function HeaderBand() {
  return (
    <div className="glow-header flex flex-col gap-3 rounded-xl border border-border bg-background p-5">
      <div className="flex flex-col gap-1.5">
        <span className="type-eyebrow text-muted-foreground">
          11 November 2026
        </span>
        <p className="type-title">Your situation now</p>
        <p className="text-muted-foreground">
          What needs you this week, and{" "}
          <a className="text-primary underline">what is coming up</a>.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm">Add a document</Button>
        <Button size="sm" variant="outline">
          What if
        </Button>
      </div>
    </div>
  );
}

/** Depth 1: the glow behind a header band, and the hero ground. */
export function GlowDemo({ tagline }: { tagline: string }) {
  return (
    <div className="flex flex-col gap-4">
      <Variant label="glow-header: behind a page's header band, on the page ground only">
        <HeaderBand />
      </Variant>
      <Variant label="surface-hero: the landing page, sign-in and welcome; the same in both themes">
        <div className="surface-hero flex flex-col gap-3 rounded-2xl p-6">
          <LogoMark className="size-10" />
          <p className="type-display max-w-md">{tagline}</p>
          <p className="max-w-prose text-hero-muted-foreground">
            Your decisions explained, your deadlines kept, drafts you send
            yourself.
          </p>
          <span className="w-fit rounded-full bg-hero-foreground px-5 py-2.5 text-sm font-semibold text-(--hero-to)">
            Get started
          </span>
        </div>
      </Variant>
    </div>
  );
}

/** What scrolls under a floating layer: fills in every strength, so the weakest shows. */
function Backdrop() {
  return (
    <div className="flex flex-col gap-2 p-3">
      <div className="flex flex-wrap gap-2">
        <Button size="sm">Primary</Button>
        <Badge variant="brand">New</Badge>
        <StatusChip tone="warning">Due in 6 days</StatusChip>
        <StatusChip tone="success">Paid</StatusChip>
      </div>
      {["Kela decision", "Payslip, October", "Rent increase notice"].map(
        (name) => (
          <div
            key={name}
            className="flex items-center gap-3 rounded-xl border border-border bg-card p-3"
          >
            <IconTile icon={FileText} size="sm" />
            <span className="type-item">{name}</span>
          </div>
        ),
      )}
    </div>
  );
}

/**
 * Depth 2: a phone's top bar (`surface-bar`: the logo and a title only) and a popover
 * (`surface-float`: any text) over content that has scrolled under them.
 */
export function FloatDemo() {
  return (
    <div className="relative h-56 overflow-hidden rounded-xl border border-border bg-background">
      {/* Pulled up under the bar, as content is once the page has scrolled. */}
      <div className="-mt-1">
        <Backdrop />
      </div>
      <div className="surface-bar absolute inset-x-0 top-0 flex h-12 items-center justify-between border-b border-border px-4">
        <Logo />
        <span className="type-item">Now</span>
      </div>
      <div className="surface-float absolute right-3 bottom-3 flex w-44 flex-col gap-1 rounded-xl border border-border p-3 text-sm shadow-lg">
        <span className="font-medium">A popover</span>
        <span className="text-muted-foreground">Settings</span>
        <a className="text-primary underline">Your file</a>
      </div>
    </div>
  );
}

/** A card that is one link; `hovered` draws its hover state still, for a look without a pointer. */
function LinkCard({ hovered = false }: { hovered?: boolean }) {
  return (
    <Card
      interactive
      className={cn(
        hovered &&
          "-translate-y-0.5 border-border-brand shadow-(--elevation-brand)",
      )}
    >
      <a
        href="#depth"
        className="flex items-center gap-3 rounded-2xl p-card outline-none"
      >
        <IconTile icon={FileText} />
        <span className="flex min-w-0 flex-col">
          <span className="type-item">Kela decision</span>
          <span className="type-small text-muted-foreground">
            {hovered ? "As under the pointer" : "Hover or focus it"}
          </span>
        </span>
      </a>
    </Card>
  );
}

/** Depth 3: a brand-tinted border and shadow on a card that is a link. */
export function HoverDemo() {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <LinkCard />
      <LinkCard hovered />
    </div>
  );
}

/** A motion utility with its replay control: the content mounts anew, so its animation runs. */
function Replay({
  label,
  utility,
  note,
  children,
}: {
  label: string;
  utility: string;
  note: string;
  children: ReactNode;
}) {
  const [run, setRun] = useState(0);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm">
          <code>{utility}</code>
          <span className="text-muted-foreground">: {note}</span>
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() => setRun((count) => count + 1)}
        >
          <Play /> {label}
        </Button>
      </div>
      <div key={run}>{children}</div>
    </div>
  );
}

const leaveRows = ["Deadline found", "Check what was read", "A draft waits"];

/** motion-leave through LeavingList: a handled row fades, then its space closes. */
function LeaveDemo() {
  const [rows, setRows] = useState(leaveRows);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm">
          <code>motion-leave</code>
          <span className="text-muted-foreground">
            : a handled row leaving a list (LeavingList)
          </span>
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() =>
            setRows((current) =>
              current.length === leaveRows.length
                ? current.filter((row) => row !== leaveRows[1])
                : leaveRows,
            )
          }
        >
          <Play /> Play the leave
        </Button>
      </div>
      <div className="flex flex-col rounded-xl border border-border bg-card px-3">
        <LeavingList
          entries={rows.map((row) => ({
            key: row,
            node: (
              <div className="flex items-center gap-3 border-t border-border py-3">
                <IconTile icon={FileText} size="sm" />
                <span className="type-item">{row}</span>
              </div>
            ),
          }))}
        />
      </div>
    </div>
  );
}

/** Every motion utility of ADR-0032 with a replay control, and the way to the page transition. */
export function MotionUtilitiesDemo() {
  return (
    <div className="flex flex-col gap-5">
      <Replay
        label="Play the entrance"
        utility="motion-enter"
        note="an element arriving; a figure arrives with its card and never counts up"
      >
        <StatTile
          className="motion-enter"
          label="Expected each month"
          value={"1 506,55 €"}
          hint="The served value, from the first frame"
          tone="brand"
        />
      </Replay>
      <Replay
        label="Play the stagger"
        utility="motion-stagger"
        note="a group's children in order, done within 600 ms"
      >
        <ul className="motion-stagger flex flex-col gap-2">
          {[
            "Deadline found",
            "Check what was read",
            "A draft waits",
            "Payslip, October",
            "Rent increase notice",
          ].map((row) => (
            <li
              key={row}
              className="flex items-center gap-3 rounded-xl border border-border bg-card p-3"
            >
              <IconTile icon={FileText} size="sm" />
              <span className="type-item">{row}</span>
            </li>
          ))}
        </ul>
      </Replay>
      <Replay
        label="Play the reveal"
        utility="motion-reveal"
        note="content opening downwards"
      >
        <Card className="motion-reveal">
          <CardContent>
            <p className="type-item">Why this amount</p>
            <p className="type-small text-muted-foreground">
              The details under a row or an explanation opening: it unfolds from
              its top edge.
            </p>
          </CardContent>
        </Card>
      </Replay>
      <div className="flex flex-col gap-2">
        <p className="text-sm">
          <code>motion-scroll</code>
          <span className="text-muted-foreground">
            : a section of the landing page rising as it scrolls into view;
            without support or with reduced motion it is simply there
          </span>
        </p>
        <Card className="motion-scroll">
          <CardContent>
            <p className="type-item">What it does</p>
            <p className="type-small text-muted-foreground">
              Driven by the scroll, not by time: scroll this card in and out of
              view.
            </p>
          </CardContent>
        </Card>
      </div>
      <LeaveDemo />
      <Replay
        label="Complete a step"
        utility="motion-pop, motion-grow"
        note="a step of the guided start completing: its check pops in, its part of the bar grows; once per step"
      >
        <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
          <div aria-hidden className="flex gap-1.5">
            <span className="h-1.5 flex-1 rounded-full bg-muted">
              <span className="block h-full rounded-full bg-primary" />
            </span>
            <span className="h-1.5 flex-1 rounded-full bg-muted">
              <span className="motion-grow block h-full rounded-full bg-primary" />
            </span>
            <span className="h-1.5 flex-1 rounded-full bg-muted" />
          </div>
          <div className="flex items-center gap-3">
            <StepCircle number={1} state="done" />
            <StepCircle number={2} state="done" moment />
            <StepCircle number={3} state="next" />
            <span className="type-item">Add your first document</span>
            <StatusChip tone="success">Done</StatusChip>
          </div>
        </div>
      </Replay>
      <div className="flex flex-col gap-2">
        <p className="text-sm">
          <code>motion-lift</code>
          <span className="text-muted-foreground">
            : a card that is one link, under the pointer or the focus
          </span>
        </p>
        <LinkCard />
      </div>
      <Replay
        label="Light the antler tips"
        utility="LogoMark animated"
        note="a brand moment: once, on the landing page, the sign-in and the first load"
      >
        <LogoMark animated className="size-16" />
      </Replay>
      <div className="flex flex-col gap-2">
        <p className="text-sm">
          <code>PageTransition</code>, <code>SharedElement</code>
          <span className="text-muted-foreground">
            : between pages, the content cross-fades and one object opens into
            its page
          </span>
        </p>
        <Link
          href="/styleguide/transition/a"
          className="w-fit text-primary underline"
        >
          Open the two transition pages
        </Link>
      </div>
    </div>
  );
}
