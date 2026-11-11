"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { useId, type ReactNode } from "react";

import { processing } from "@/app/(app)/documents/document-status";
import { linkClass } from "@/components/objects/entry-cards";
import { buttonVariants } from "@/components/ui/button";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

export type StepState = "done" | "next" | "later";

export type StartSteps = {
  questions: StepState;
  document: StepState;
  review: StepState;
};

/**
 * The guided start's three steps, each from a view the app already serves (task 10.3): the
 * questions from `GET /v1/me` (what onboarding still requires), a first document and its review
 * from `GET /v1/documents`. The first step not done is the next one. Null once all are done.
 */
export function startSteps(
  me: S["MeView"],
  documents: S["DocumentItem"][],
): StartSteps | null {
  const done = [
    me.onboarding.missing_required.length === 0,
    documents.length > 0,
    documents.some((document) => document.status === "reviewed"),
  ];
  const next = done.indexOf(false);
  if (next === -1) return null;
  const [questions, document, review] = done.map((isDone, index) =>
    isDone ? "done" : index === next ? "next" : "later",
  ) as [StepState, StepState, StepState];
  return { questions, document, review };
}

const tone: Record<StepState, StatusTone> = {
  done: "success",
  next: "info",
  later: "neutral",
};

export function GuidedStart({
  steps,
  documents,
}: {
  steps: StartSteps;
  documents: S["DocumentItem"][];
}) {
  const t = useTranslations("now.start");
  const id = useId();
  const states = Object.values(steps);
  const done = states.filter((state) => state === "done").length;
  // The newest document read and waiting for the user (the view lists newest first).
  const toCheck = documents.find((document) => document.status === "extracted");
  const reading = documents.some(processing);
  // Nothing read to check: every document ended `failed` (an unsupported type, say).
  const failed =
    documents.length > 0 &&
    documents.every((document) => document.status === "failed");
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-4 rounded-xl border border-border bg-card p-card shadow-xs"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id={id} className="font-heading text-xl font-medium tracking-tight">
          {t("title")}
        </h2>
        <span className="text-sm font-medium text-muted-foreground">
          {t("progress", { done })}
        </span>
      </div>
      <p className="text-sm text-muted-foreground">{t("intro")}</p>
      {/* The bar repeats the line above for the eye. */}
      <div aria-hidden className="flex gap-1.5">
        {states.map((state, index) => (
          <span
            key={index}
            className={
              state === "done"
                ? "h-1.5 flex-1 rounded-full bg-primary"
                : "h-1.5 flex-1 rounded-full bg-muted"
            }
          />
        ))}
      </div>
      <ol className="flex flex-col">
        <Step number={1} state={steps.questions} title={t("questions.title")}>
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
        <Step number={2} state={steps.document} title={t("document.title")}>
          <p>{t("document.body")}</p>
        </Step>
        <Step number={3} state={steps.review} title={t("review.title")}>
          <p>{t("review.body")}</p>
          {steps.review !== "done" && reading && <p>{t("review.reading")}</p>}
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
    </section>
  );
}

function Step({
  number,
  state,
  title,
  children,
}: {
  number: number;
  state: StepState;
  title: string;
  children: ReactNode;
}) {
  const t = useTranslations("now.start.status");
  return (
    <li className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3 border-t border-border py-3">
      <span
        aria-hidden
        className={
          state === "done"
            ? "flex size-8 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground"
            : "flex size-8 items-center justify-center rounded-full border border-border text-sm font-semibold text-muted-foreground"
        }
      >
        {number}
      </span>
      <div className="flex min-w-0 flex-col gap-1.5 text-sm text-muted-foreground">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="text-[15px] font-medium text-foreground">{title}</h3>
          <StatusChip tone={tone[state]}>{t(state)}</StatusChip>
        </div>
        {state !== "done" && children}
      </div>
    </li>
  );
}
