"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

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

/**
 * Called with each command a button starts and its result, which rejects on a refusal (shown
 * under the button): a caller chaining on it handles the rejection too.
 */
export type OnRun = (action: S["UserAction"], result: Promise<unknown>) => void;

/**
 * One button per action the view lists, each running that command on `on`; `children` are further
 * buttons of the screen in the same row.
 */
export function ActionButtons({
  actions,
  on,
  onRun,
  children,
}: {
  actions: S["UserAction"][];
  on: S["ObjectRef"];
  onRun?: OnRun;
  children?: ReactNode;
}) {
  const shown = actions.filter(isIdAction);
  if (shown.length === 0 && !children) return null;
  return (
    <div className="flex flex-wrap items-start gap-2 pt-1.5">
      {shown.map((action) => (
        <ActionButton key={action} action={action} on={on} onRun={onRun} />
      ))}
      {children}
    </div>
  );
}

function ActionButton({
  action,
  on,
  onRun,
}: {
  action: IdAction;
  on: S["ObjectRef"];
  onRun?: OnRun;
}) {
  const t = useTranslations("objects.action");
  const tErrors = useTranslations("errors");
  const command = useCommand(action);
  return (
    <>
      <Button
        variant="outline"
        disabled={command.isPending}
        onClick={() => {
          const result = command.mutateAsync({
            [inputKey[action]]: on.id,
          } as CommandInput<IdAction>);
          // A refusal shows below; `mutateAsync` rejects with it too.
          result.catch(() => undefined);
          onRun?.(action, result);
        }}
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
