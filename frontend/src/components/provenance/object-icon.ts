import {
  Bell,
  BookOpen,
  CalendarClock,
  CircleDot,
  FileSearch,
  FileText,
  FlaskConical,
  HandCoins,
  Lightbulb,
  ListChecks,
  MessageSquare,
  PenLine,
  Repeat,
  Scale,
  ScrollText,
  UserRound,
  type LucideIcon,
} from "lucide-react";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** An object's icon wherever it is named by its type: a chat's object card, a provenance step. */
export const OBJECT_ICON: Record<S["ObjectType"], LucideIcon> = {
  user: UserRound,
  document: FileText,
  extraction: FileSearch,
  fact: ListChecks,
  decision: Scale,
  benefit: HandCoins,
  deadline: CalendarClock,
  obligation: Repeat,
  finding: Lightbulb,
  scenario: FlaskConical,
  draft: PenLine,
  citation: BookOpen,
  event: CircleDot,
  notification: Bell,
  chat_message: MessageSquare,
  explanation: ScrollText,
};
