import {
  HandCoins,
  House,
  LifeBuoy,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** A benefit's icon at the head of its card (Benefits, What if's result). Decoration. */
export const BENEFIT_ICON: Record<S["BenefitCode"], LucideIcon> = {
  yleistuki: HandCoins,
  housing_allowance: House,
  toimeentulotuki: LifeBuoy,
  other: Wallet,
};
