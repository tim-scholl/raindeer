"use client";

import { ListChecks } from "lucide-react";
import { useMessages, useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { numberSources, originsOf } from "@/components/objects/claim-sources";
import {
  Claims,
  ClaimsFoot,
  type SharedSources,
} from "@/components/objects/claims";
import { useValueFormat } from "@/components/objects/format";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import {
  ApiError,
  errorKey,
  problemKey,
  useCommand,
  type ErrorKey,
  type Problem,
} from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { field as fieldClass } from "../drafts";
import { DraftCard } from "./draft-card";

type S = components["schemas"];

// update_draft_fields' own limit, for a field the spec gives none (or a type without a spec).
const API_MAX_LENGTH = 10_000;
// The merged fields' limit (ADR-0008 amendment 2026-11-04, `total_too_long`).
const TOTAL_MAX_LENGTH = 20_000;

// The field a 422 problem is about (`["body", "fields", name]`); null for the request's others.
const fieldOf = ({ loc }: Problem) =>
  loc.length === 3 && loc[0] === "body" && loc[1] === "fields"
    ? String(loc[2])
    : null;

/** A field's or code's label; a name or code without a message shows as itself. */
function useLabels() {
  const t = useTranslations("drafts");
  const { field, code } = useMessages().drafts;
  return {
    field: (name: string) =>
      Object.hasOwn(field, name)
        ? t(`field.${name as keyof typeof field}`)
        : name,
    code: (value: string) =>
      Object.hasOwn(code, value)
        ? t(`code.${value as keyof typeof code}`)
        : value,
  };
}

/**
 * The draft's fields in the spec's order (ADR-0025): a slot's value with its origin, a drafted
 * field's claims until the user edits it, text and choices as inputs while the draft is editable.
 * Saving sends the changed fields; the API returns a ready draft to drafting.
 */
/** A drafted field the user hasn't changed shows the drafter's claims. */
const isClaimed = (field: S["DraftFieldView"]) =>
  field.kind === "drafted" && !field.user_edited && field.claims.length > 0;

export function Fields({
  draft,
  spec,
  editable,
}: {
  draft: S["DraftDetail"];
  spec: S["DraftSpecView"] | null;
  editable: boolean;
}) {
  const t = useTranslations("drafts.fields");
  const tErrors = useTranslations("errors");
  const command = useCommand("update_draft_fields");
  const sourcesId = useId();
  const [edits, setEdits] = useState<Record<string, string>>({});
  // shortcut: until task 7.14 the view lists only the stored fields, untyped, and no
  // `spec_version`; the spec's fields fill the gaps (a stored one outside the spec is dropped, as
  // the API refuses it), a slot without its value left out (the letter has it). Off once 7.14
  // sets `spec_version`.
  const details: S["DraftFieldView"][] =
    spec && draft.spec_version === null
      ? spec.fields.flatMap((field) => {
          const detail = draft.field_details.find((d) => d.name === field.name);
          if (!detail && field.kind === "slot") return [];
          return [
            {
              name: field.name,
              text: draft.fields[field.name] ?? null,
              value: null,
              claims: [],
              user_edited: false,
              ...detail,
              kind: detail?.kind ?? field.kind,
            },
          ];
        })
      : draft.field_details;
  const changed = Object.fromEntries(
    Object.entries(edits).filter(
      ([name, text]) =>
        text !== (details.find((f) => f.name === name)?.text ?? ""),
    ),
  );
  const dirty = Object.keys(changed).length > 0;
  // One foot for the card: the drafted fields' claims, their sources numbered once across the
  // fields and the origins of their values (a field being edited keeps its sources listed).
  const drafted = details
    .filter((field) => isClaimed(field))
    .flatMap((field) => field.claims);
  const shared: SharedSources = {
    id: sourcesId,
    sources: numberSources(drafted).sources,
  };
  // Each problem at its field; the others above the form, with a summary when any is at a field
  // so the alert names that too.
  const problems =
    command.error instanceof ApiError ? command.error.problems : [];
  const shown = (problem: Problem) =>
    details.some((field) => field.name === fieldOf(problem));
  const above: ErrorKey[] = !command.isError
    ? []
    : problems.length === 0
      ? [errorKey(command.error)]
      : [
          ...new Set([
            ...problems.filter((p) => !shown(p)).map(problemKey),
            ...(problems.some(shown) ? (["invalid_input"] as const) : []),
          ]),
        ];
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (dirty)
      command.mutate(
        { draft_id: draft.id, fields: changed },
        { onSuccess: () => setEdits({}) },
      );
  };
  return (
    <DraftCard icon={ListChecks} title={t("title")}>
      {details.length === 0 ? (
        <p className="text-muted-foreground">{t("none")}</p>
      ) : (
        <form onSubmit={save} className="flex flex-col gap-4">
          {above.length > 0 && (
            <div role="alert" className="text-sm text-destructive">
              {above.map((key) => (
                <p key={key}>{tErrors(key)}</p>
              ))}
            </div>
          )}
          {details.map((field) => (
            <Field
              key={field.name}
              field={field}
              spec={spec?.fields.find((f) => f.name === field.name)}
              errors={[
                ...new Set(
                  problems
                    .filter((p) => fieldOf(p) === field.name)
                    .map((p) => tErrors(problemKey(p))),
                ),
              ]}
              editable={editable}
              shared={shared}
              text={edits[field.name]}
              onChange={(text) =>
                setEdits((current) => ({ ...current, [field.name]: text }))
              }
            />
          ))}
          <ClaimsFoot
            id={sourcesId}
            sources={shared.sources}
            origins={originsOf(drafted)}
          />
          {editable && (
            <>
              <p className="text-sm text-muted-foreground">
                {t("total", { count: TOTAL_MAX_LENGTH })}
              </p>
              {draft.status === "ready" && (
                <p className="text-sm text-muted-foreground">{t("reopens")}</p>
              )}
              <Button
                type="submit"
                className="w-fit"
                disabled={!dirty || command.isPending}
              >
                {t("save")}
              </Button>
            </>
          )}
        </form>
      )}
    </DraftCard>
  );
}

function Field({
  field,
  spec,
  errors,
  editable,
  shared,
  text,
  onChange,
}: {
  field: S["DraftFieldView"];
  spec: S["DraftFieldSpec"] | undefined;
  // The last save's messages for this field.
  errors: string[];
  editable: boolean;
  shared: SharedSources;
  // The user's unsaved text; undefined while unchanged.
  text: string | undefined;
  onChange: (text: string) => void;
}) {
  const t = useTranslations("drafts.fields");
  const labels = useLabels();
  const format = useValueFormat();
  const id = useId();
  const [editing, setEditing] = useState(false);
  const value = text ?? field.text ?? "";
  const label = (
    <>
      {labels.field(field.name)}
      {spec?.required && (
        <>
          {" "}
          <span className="font-normal text-muted-foreground">
            ({t("required")})
          </span>
        </>
      )}
    </>
  );
  const heading = <span className="text-sm font-medium">{label}</span>;
  const row = "flex min-w-0 flex-col gap-1";
  const invalid = errors.length > 0;
  const error = invalid && (
    <span id={`${id}-error`} className="text-sm text-destructive">
      {errors.join(" ")}
    </span>
  );

  if (field.kind === "slot")
    return (
      <div className={row}>
        {heading}
        {field.value ? (
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">
              {format.slot(field.value.value, field.value.unit)}
            </span>
            <ProvenanceBadge kind={field.value.provenance} />
          </span>
        ) : (
          <span className="text-muted-foreground">{t("notAvailable")}</span>
        )}
        {error}
      </div>
    );

  const claimed = isClaimed(field);
  if (!editable || (claimed && !editing))
    return (
      <div className={row}>
        {heading}
        {claimed ? (
          <Claims claims={field.claims} shared={shared} />
        ) : (
          <span className="break-words whitespace-pre-wrap">
            {field.kind === "choice" && field.text
              ? labels.code(field.text)
              : field.text}
          </span>
        )}
        {editable && (
          <Button
            type="button"
            variant="outline"
            className="w-fit"
            onClick={() => setEditing(true)}
          >
            {t("edit", { field: labels.field(field.name) })}
          </Button>
        )}
        {error}
      </div>
    );

  if (field.kind === "choice")
    return (
      <div className={row}>
        <label htmlFor={id} className="text-sm font-medium">
          {label}
        </label>
        <select
          id={id}
          value={value}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-error` : undefined}
          onChange={(event) => onChange(event.target.value)}
          // As wide as its longest choice, but never past the card on a phone.
          className={cn(fieldClass, "max-w-full self-start")}
        >
          <option value="">{t("choose")}</option>
          {(spec?.codes ?? []).map((code) => (
            <option key={code} value={code}>
              {labels.code(code)}
            </option>
          ))}
        </select>
        {error}
      </div>
    );

  return (
    <div className={row}>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {field.user_edited && (
        <span className="text-sm text-muted-foreground">{t("edited")}</span>
      )}
      <textarea
        id={id}
        value={value}
        rows={4}
        maxLength={spec?.max_length ?? API_MAX_LENGTH}
        aria-invalid={invalid || undefined}
        aria-describedby={
          [spec?.max_length && `${id}-limit`, invalid && `${id}-error`]
            .filter(Boolean)
            .join(" ") || undefined
        }
        onChange={(event) => onChange(event.target.value)}
        className={cn(fieldClass, "py-2 leading-relaxed")}
      />
      {spec?.max_length && (
        <span id={`${id}-limit`} className="text-sm text-muted-foreground">
          {t("limit", { count: spec.max_length })}
        </span>
      )}
      {error}
    </div>
  );
}
