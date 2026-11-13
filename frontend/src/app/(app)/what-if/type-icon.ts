import {
  BriefcaseBusiness,
  DoorOpen,
  House,
  Users,
  type LucideIcon,
} from "lucide-react";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** A scenario type's icon: the picker's cards, the saved scenarios, the saved view. Decoration. */
export const SCENARIO_ICON: Record<S["ScenarioType"], LucideIcon> = {
  take_job: BriefcaseBusiness,
  job_ends: DoorOpen,
  move_or_rent_change: House,
  household_change: Users,
};
