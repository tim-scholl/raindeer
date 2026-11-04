"use client";

import { useMessages, useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Claims } from "@/components/objects/claims";
import { useValueFormat } from "@/components/objects/format";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { errorKey, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { Section } from "@/components/objects/section";
import { field as fieldClass } from "../drafts";

type S = components["schemas"];

// update_draft_fields' own limit, for a field the spec gives none (or a type without a spec).
const API_MAX_LENGTH = 10_000;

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
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (dirty)
      command.mutate(
        { draft_id: draft.id, fields: changed },
        { onSuccess: () => setEdits({}) },
      );
  };
  return (
    <Section title={t("title")}>
      {details.length === 0 ? (
        <p className="pb-2 text-muted-foreground">{t("none")}</p>
      ) : (
        <form onSubmit={save} className="flex flex-col gap-4 pb-2">
          {details.map((field) => (
            <Field
              key={field.name}
              field={field}
              spec={spec?.fields.find((f) => f.name === field.name)}
              editable={editable}
              text={edits[field.name]}
              onChange={(text) =>
                setEdits((current) => ({ ...current, [field.name]: text }))
              }
            />
          ))}
          {editable && (
            <>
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
          {command.isError && (
            <p role="alert" className="text-sm text-destructive">
              {tErrors(errorKey(command.error))}
            </p>
          )}
        </form>
      )}
    </Section>
  );
}

function Field({
  field,
  spec,
  editable,
  text,
  onChange,
}: {
  field: S["DraftFieldView"];
  spec: S["DraftFieldSpec"] | undefined;
  editable: boolean;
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
      </div>
    );

  const claimed =
    field.kind === "drafted" && !field.user_edited && field.claims.length > 0;
  if (!editable || (claimed && !editing))
    return (
      <div className={row}>
        {heading}
        {claimed ? (
          <Claims claims={field.claims} />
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
          onChange={(event) => onChange(event.target.value)}
          className={cn(fieldClass, "self-start")}
        >
          <option value="">{t("choose")}</option>
          {(spec?.codes ?? []).map((code) => (
            <option key={code} value={code}>
              {labels.code(code)}
            </option>
          ))}
        </select>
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
        aria-describedby={spec?.max_length ? `${id}-limit` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={cn(fieldClass, "py-2 leading-relaxed")}
      />
      {spec?.max_length && (
        <span id={`${id}-limit`} className="text-sm text-muted-foreground">
          {t("limit", { count: spec.max_length })}
        </span>
      )}
    </div>
  );
}
