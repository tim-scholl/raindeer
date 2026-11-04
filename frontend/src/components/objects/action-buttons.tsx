"use client";

import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { errorKey, useCommand, type CommandInput } from "@/lib/api/use-command";

type S = components["schemas"];

// The view's actions that need only the object's id. The draft actions and a correction need
// more input, so their screens (8.7, 8.10, 8.11) offer them.
const inputKey = {
  accept_finding: "finding_id",
  dismiss_finding: "finding_id",
  track_deadline: "deadline_id",
  dismiss_deadline: "deadline_id",
  complete_deadline: "deadline_id",
  confirm_fact: "fact_id",
  dismiss_fact: "fact_id",
  retry_document: "document_id",
} as const;
type IdAction = keyof typeof inputKey;

const isIdAction = (action: S["UserAction"]): action is IdAction =>
  Object.hasOwn(inputKey, action);

/** One button per action the view lists, each running that command on `on`. */
export function ActionButtons({
  actions,
  on,
}: {
  actions: S["UserAction"][];
  on: S["ObjectRef"];
}) {
  const shown = actions.filter(isIdAction);
  if (shown.length === 0) return null;
  return (
    <div className="flex flex-wrap items-start gap-2 pt-1.5">
      {shown.map((action) => (
        <ActionButton key={action} action={action} on={on} />
      ))}
    </div>
  );
}

function ActionButton({
  action,
  on,
}: {
  action: IdAction;
  on: S["ObjectRef"];
}) {
  const t = useTranslations("objects.action");
  const tErrors = useTranslations("errors");
  const command = useCommand(action);
  return (
    <>
      <Button
        variant="outline"
        disabled={command.isPending}
        onClick={() =>
          command.mutate({
            [inputKey[action]]: on.id,
          } as CommandInput<IdAction>)
        }
      >
        {t(action)}
      </Button>
      {command.isError && (
        <p role="alert" className="basis-full text-sm text-destructive">
          {tErrors(errorKey(command.error))}
        </p>
      )}
    </>
  );
}
