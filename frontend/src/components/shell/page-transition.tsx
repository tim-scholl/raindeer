"use client";

import * as React from "react";
import type { ReactNode } from "react";

// React's <ViewTransition> is in the React that Next's App Router bundles, not in the `react`
// package the unit tests load; without it, and in a browser without view transitions, the
// content simply changes.
const ViewTransition: typeof React.ViewTransition | undefined =
  React.ViewTransition;

/**
 * A page's content between navigations (ADR-0032): the old fades out, the new fades in and rises
 * (`.page` in globals.css). Goes in a `template.tsx`, which mounts anew on every navigation; a
 * layout persists, so nothing would enter or leave there.
 */
export function PageTransition({ children }: { children: ReactNode }) {
  if (!ViewTransition) return children;
  return (
    <ViewTransition enter="page" exit="page" default="none">
      {children}
    </ViewTransition>
  );
}

/**
 * One object on two pages (a document's card and the document): with the same `name` on both, it
 * moves and resizes from one into the other instead of leaving and arriving.
 */
export function SharedElement({
  name,
  children,
}: {
  name: string;
  children: ReactNode;
}) {
  if (!ViewTransition) return children;
  return (
    <ViewTransition name={name} share="morph" default="none">
      {children}
    </ViewTransition>
  );
}
