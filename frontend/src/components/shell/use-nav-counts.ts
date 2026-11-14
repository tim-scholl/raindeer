"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/use-command";

import type { NavKey } from "./nav-items";

export type CountKey = Extract<NavKey, "documents" | "drafts" | "timeline">;
export type NavCounts = Partial<Record<CountKey, number>>;

export const counted = (key: NavKey): key is CountKey =>
  key === "documents" || key === "drafts" || key === "timeline";

/**
 * What waits for the user, from the views the screens already query under the same keys, so the
 * shell shares their cache and every command's invalidation refreshes it. Missing while loading
 * or after an error: the shell then shows no count.
 */
export function useNavCounts(): NavCounts {
  const now = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  const documents = useQuery({
    queryKey: ["documents"],
    queryFn: () => unwrap(api.GET("/v1/documents")),
  });
  return {
    // Read and waiting for the user's review (ADR-0016).
    documents: documents.data?.documents.filter(
      (document) => document.status === "extracted",
    ).length,
    drafts: now.data?.drafts_needing_action.length,
    timeline: now.data?.open_deadline_count,
  };
}
