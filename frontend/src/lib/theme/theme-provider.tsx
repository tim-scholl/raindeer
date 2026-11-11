"use client";

import { createContext, useCallback, useContext, useState } from "react";
import type { ReactNode } from "react";

import { themeCookie, type Theme, type ThemeChoice } from "./theme";

type ThemeState = {
  choice: ThemeChoice;
  choose: (choice: ThemeChoice) => void;
};

const ThemeContext = createContext<ThemeState | null>(null);

/**
 * The theme the root layout rendered (from the cookie), and a way to change it: the cookie for
 * the next render, `data-theme` on `<html>` for this one. "system" drops both, so the CSS follows
 * `prefers-color-scheme` again.
 */
export function ThemeProvider({
  initial,
  children,
}: {
  initial: Theme | null;
  children: ReactNode;
}) {
  const [choice, setChoice] = useState<ThemeChoice>(initial ?? "system");
  const choose = useCallback((next: ThemeChoice) => {
    document.cookie = themeCookie(next);
    if (next === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = next;
    setChoice(next);
  }, []);
  return <ThemeContext value={{ choice, choose }}>{children}</ThemeContext>;
}

export function useTheme(): ThemeState {
  const state = useContext(ThemeContext);
  if (!state) throw new Error("useTheme needs a ThemeProvider");
  return state;
}
