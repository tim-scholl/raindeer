import {
  ClipboardCheck,
  FileQuestion,
  FileSearch,
  Gavel,
  HandCoins,
  Hourglass,
  MailCheck,
  MessageSquareReply,
  PenLine,
  RefreshCw,
  Scale,
  Send,
  type LucideIcon,
} from "lucide-react";

import type { StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** A draft type's icon: the list's cards. Decoration. */
export const DRAFT_ICON: Record<S["DraftType"], LucideIcon> = {
  reconsideration_request: Scale,
  appeal: Gavel,
  change_report: RefreshCw,
  data_request: FileSearch,
  benefit_application_preparation: HandCoins,
  decision_grounds_request: FileQuestion,
  information_request_reply: MessageSquareReply,
};

/** A status group's icon on the list. Decoration. */
export const STATUS_ICON: Record<S["DraftStatus"], LucideIcon> = {
  drafting: PenLine,
  ready: ClipboardCheck,
  submitted: Send,
  awaiting: Hourglass,
  answered: MailCheck,
  discarded: PenLine,
};

/** A status chip's tone: the list's cards and the draft's Status card (owner, 2026-11-13). */
export const STATUS_TONE: Record<S["DraftStatus"], StatusTone> = {
  drafting: "neutral",
  ready: "info",
  submitted: "success",
  awaiting: "info",
  answered: "success",
  discarded: "neutral",
};
