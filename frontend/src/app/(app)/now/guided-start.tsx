"use client";

import { ListChecks } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useId, useState, type ReactNode } from "react";

import { processing } from "@/app/(app)/documents/document-status";
import { linkClass } from "@/components/objects/entry-cards";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import { StepCircle } from "@/components/ui/step-circle";
import type { components } from "@/lib/api/schema";
import {
  readStartRecord,
  writeStartRecord,
  type StartRecord,
} from "@/lib/start-record";
import { cn } from "@/lib/utils";

type S = components["schemas"];

export type StepState = "done" | "next" | "later";

export type StartSteps = {
  questions: StepState;
  document: StepState;
  review: StepState;
};

export type StartStep = keyof StartSteps;

const order: StartStep[] = ["questions", "document", "review"];

/**
 * The guided start's three steps, each from a view the app already serves (task 10.3): the
 * questions from `GET /v1/me` (what onboarding still requires), a first document and its review
 * from `GET /v1/documents`. The first step not done is the next one; all three are "done" once
 * the start is through.
 */
export function startSteps(
  me: S["MeView"],
  documents: S["DocumentItem"][],
): StartSteps {
  const done = [
    me.onboarding.missing_required.length === 0,
    documents.length > 0,
    documents.some((document) => document.status === "reviewed"),
  ];
  const next = done.indexOf(false);
  const [questions, document, review] = done.map((isDone, index) =>
    isDone ? "done" : index === next ? "next" : "later",
  ) as [StepState, StepState, StepState];
  return { questions, document, review };
}

export const startOpen = (steps: StartSteps) =>
  order.some((step) => steps[step] !== "done");

/**
 * Whether the start shows and which steps get their moment, against what this browser had shown
 * when the visit began (`record`), and the record to keep (task 10.15):
 * - while a step is open the start shows, and a done step this browser hasn't shown done gets its
 *   moment;
 * - once all are done it shows one visit more, finished, where this browser saw it open and not
 *   yet finished; otherwise it is gone (Aleksi's file on a new device shows nothing).
 */
export function startDisplay(
  steps: StartSteps,
  record: StartRecord | null,
): { show: boolean; moments: StartStep[]; record: StartRecord } {
  const done = order.filter((step) => steps[step] === "done");
  const open = done.length < order.length;
  const shownFinished = order.every((step) => record?.done.includes(step));
  const show = open || (record !== null && record.open && !shownFinished);
  const moments = show
    ? done.filter((step) => !record?.done.includes(step))
    : [];
  return {
    show,
    moments,
    record: { open: (record?.open ?? false) || open, done },
  };
}

/** `startDisplay` for this visit: the record as the visit found it, kept up to date as steps end. */
export function useStartDisplay(steps: StartSteps) {
  const [found] = useState(readStartRecord);
  const display = startDisplay(steps, found);
  const { open, done } = display.record;
  const doneList = done.join();
  useEffect(() => {
    writeStartRecord({ open, done: doneList ? doneList.split(",") : [] });
  }, [open, doneList]);
  return display;
}

const tone: Record<StepState, StatusTone> = {
  done: "success",
  next: "info",
  later: "neutral",
};

export function GuidedStart({
  steps,
  moments,
  documents,
}: {
  steps: StartSteps;
  moments: StartStep[];
  documents: S["DocumentItem"][];
}) {
  const t = useTranslations("now.start");
  const id = useId();
  const done = order.filter((step) => steps[step] === "done").length;
  // The newest document read and waiting for the user (the view lists newest first).
  const toCheck = documents.find((document) => document.status === "extracted");
  const reading = documents.some(processing);
  // Nothing read to check: every document ended `failed` (an unsupported type, say).
  const failed =
    documents.length > 0 &&
    documents.every((document) => document.status === "failed");
  const step = (key: StartStep) => ({
    number: order.indexOf(key) + 1,
    state: steps[key],
    moment: moments.includes(key),
  });
  return (
    <section aria-labelledby={id}>
      <Card>
        <CardHead
          icon={ListChecks}
          eyebrow={t("progress", { done })}
          title={t("title")}
          titleId={id}
        />
        <CardContent>
          <p className="type-small text-muted-foreground">{t("intro")}</p>
          {/* The bar repeats the progress line for the eye; a step just done grows into it. */}
          <div aria-hidden className="flex gap-1.5">
            {order.map((key) => (
              <span key={key} className="h-1.5 flex-1 rounded-full bg-muted">
                {steps[key] === "done" && (
                  <span
                    className={cn(
                      "block h-full rounded-full bg-primary",
                      moments.includes(key) && "motion-grow",
                    )}
                  />
                )}
              </span>
            ))}
          </div>
          <ol className="flex flex-col gap-1">
            <Step {...step("questions")} title={t("questions.title")}>
              <p>{t("questions.body")}</p>
              {steps.questions !== "done" && (
                <Link
                  href="/onboarding"
                  className={buttonVariants({
                    variant: steps.questions === "next" ? "default" : "outline",
                    className: "self-start",
                  })}
                >
                  {t("questions.action")}
                </Link>
              )}
            </Step>
            <Step {...step("document")} title={t("document.title")}>
              <p>{t("document.body")}</p>
            </Step>
            <Step {...step("review")} title={t("review.title")}>
              <p>{t("review.body")}</p>
              {steps.review !== "done" && reading && (
                <p>{t("review.reading")}</p>
              )}
              {steps.review !== "done" && failed && (
                <p>{t("review.failed", { count: documents.length })}</p>
              )}
              {steps.review !== "done" && toCheck && (
                <Link href={`/documents/${toCheck.id}`} className={linkClass}>
                  {t("review.action")}
                </Link>
              )}
            </Step>
          </ol>
        </CardContent>
      </Card>
    </section>
  );
}

/** A step: its circle, title and state; the next step is highlighted and says what to do. */
function Step({
  number,
  state,
  moment,
  title,
  children,
}: {
  number: number;
  state: StepState;
  moment: boolean;
  title: string;
  children: ReactNode;
}) {
  const t = useTranslations("now.start.status");
  return (
    <li
      className={cn(
        "grid grid-cols-[2rem_minmax(0,1fr)] gap-3 rounded-xl border p-3",
        state === "next"
          ? "border-brand bg-brand-subtle"
          : "border-transparent",
      )}
    >
      <StepCircle number={number} state={state} moment={moment} />
      <div className="flex min-w-0 flex-col gap-1.5 text-sm text-muted-foreground">
        <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="type-item text-foreground">{title}</h3>
          <StatusChip tone={tone[state]}>{t(state)}</StatusChip>
        </div>
        {state !== "done" && children}
      </div>
    </li>
  );
}
