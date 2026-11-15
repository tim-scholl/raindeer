"use client";

import { createContext, useContext } from "react";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** What an answer's cards may ask of the page around the panel. */
export type ChatActions = {
  /**
   * Opens a catalog simulation in its type's form, filled in with the inputs it took from the
   * question (D7). Absent where the page has no such form.
   */
  openInForm?: (simulation: S["CatalogSimulationView"]) => void;
};

const ChatActionsContext = createContext<ChatActions>({});

export const ChatActionsProvider = ChatActionsContext.Provider;
export const useChatActions = () => useContext(ChatActionsContext);
