import { useMessages } from "next-intl";

type Texts = {
  inputs: Record<string, { label: string; codes?: Record<string, string> }>;
  changes: { item: Record<string, string> };
  confirm: { fact: Record<string, string> };
};

// Message keys are flat: the API's dots become underscores (`income.earned_monthly_gross`).
const flat = (name: string) => name.replaceAll(".", "_");

/**
 * Words for the codes the API sends: the spec's input names and their choices, the what-changes
 * items and the fact keys a confirmation writes. A code without a text shows as itself, so a new
 * one is seen rather than hidden (a new scenario type needs its texts).
 */
export function useWhatIfLabels() {
  const texts = useMessages().whatIf as unknown as Texts;
  return {
    input: (name: string) => texts.inputs[name]?.label ?? name,
    choice: (name: string, code: string) =>
      texts.inputs[name]?.codes?.[code] ?? code,
    item: (code: string) => texts.changes.item[code] ?? code,
    fact: (key: string) => texts.confirm.fact[flat(key)] ?? key,
  };
}
