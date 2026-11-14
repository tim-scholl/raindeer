"use client";

import { Pencil } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type Ref } from "react";

import type { Question } from "@/app/(app)/onboarding/questions";
import { ActionButtons } from "@/components/objects/action-buttons";
import { Period } from "@/components/objects/values";
import { OriginIcon, origin, underline } from "@/components/provenance/origin";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { Button } from "@/components/ui/button";
import { StatusChip } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { CorrectFact } from "./correct-fact";
import { useFactText } from "./values";

type S = components["schemas"];

/**
 * A row's correction: whether its form is open, and the "Correct" button, which takes the focus
 * after a cancel and on the row a correction made (`focus`). That focus is taken once:
 * `onFocused` lets the page forget it, so a row mounted again later (a months table reopened)
 * doesn't pull the focus.
 */
export function useCorrection(focus: boolean, onFocused: () => void) {
  const [correcting, setCorrecting] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (cancelled || focus) button.current?.focus();
    if (focus) onFocused();
    // Only when the focus is asked for; a new callback each render changes nothing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cancelled, focus]);
  return {
    correcting,
    button,
    start: () => {
      setCancelled(false);
      setCorrecting(true);
    },
    cancel: () => {
      setCorrecting(false);
      setCancelled(true);
    },
  };
}

/** The edit control, named after the value it corrects ("Correct Rent"). */
export function CorrectButton({
  label,
  ref,
  onClick,
}: {
  label: string;
  ref: Ref<HTMLButtonElement>;
  onClick: () => void;
}) {
  const t = useTranslations("file");
  return (
    <Button
      ref={ref}
      variant="ghost"
      size="lg"
      aria-label={t("correctLabel", { label })}
      onClick={onClick}
    >
      <Pencil aria-hidden />
      {t("correct")}
    </Button>
  );
}

export function ToCheckChip() {
  const t = useTranslations("file");
  return <StatusChip tone="warning">{t("toCheck")}</StatusChip>;
}

/**
 * A fact's value underlined by its origin with its icon (ADR-0031), a button opening the origin
 * chain; its name says the origin, as `Claims` does in running text.
 */
export function OriginValue({
  fact,
  question,
}: {
  fact: S["FactItem"];
  question: Question | undefined;
}) {
  const t = useTranslations("provenance");
  const factText = useFactText();
  const text = factText(question, fact.value, fact.unit);
  const kind = fact.provenance;
  return (
    <ProvenanceDrawer
      of={{ type: "fact", id: fact.id }}
      value={(value) => factText(question, value, fact.unit)}
    >
      <button
        type="button"
        aria-label={`${text} ${t("inText", { origin: t(`kind.${kind}`) })}. ${t("showOrigin")}`}
        data-origin={kind}
        className={cn(
          "rounded-sm text-start font-semibold outline-none hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/50",
          underline,
          origin[kind].line,
        )}
      >
        {text}
        <OriginIcon kind={kind} />
      </button>
    </ProvenanceDrawer>
  );
}

/**
 * One value of the file: its label, the value with its origin, its validity, and what the user
 * can do with it; a value to check carries the chip and its confirm and dismiss.
 */
export function FactRow({
  fact,
  label,
  question,
  focus,
  onFocused,
  onCorrected,
}: {
  fact: S["FactItem"];
  label: string;
  question: Question | undefined;
  focus: boolean;
  onFocused: () => void;
  onCorrected: (id: string) => void;
}) {
  const id = useId();
  const { correcting, button, start, cancel } = useCorrection(focus, onFocused);
  const toCheck = fact.status === "proposed";
  const correctable = question && fact.actions.includes("correct_fact");
  const correct = correctable && (
    <CorrectButton ref={button} label={label} onClick={start} />
  );
  return (
    <div
      role="listitem"
      aria-labelledby={id}
      className="flex flex-col gap-1.5 py-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <span id={id} className="text-sm text-muted-foreground">
          {label}
        </span>
        {toCheck && <ToCheckChip />}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <OriginValue fact={fact} question={question} />
        {/* A confirmed value's one action stands beside it; a value to check has a bar below. */}
        {!toCheck && !correcting && correct}
      </div>
      {fact.valid_from && (
        <span className="type-small text-muted-foreground">
          <Period value={{ start: fact.valid_from, end: fact.valid_to }} />
        </span>
      )}
      {correcting && question ? (
        <CorrectFact
          fact={fact}
          question={question}
          label={label}
          onCancel={cancel}
          onCorrected={onCorrected}
        />
      ) : (
        toCheck && (
          <div className="flex flex-wrap items-start gap-2">
            <ActionButtons
              actions={fact.actions}
              on={{ type: "fact", id: fact.id }}
            />
            {correct && <span className="pt-2.5">{correct}</span>}
          </div>
        )
      )}
    </div>
  );
}
