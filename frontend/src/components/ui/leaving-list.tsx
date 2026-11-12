"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { cn } from "@/lib/utils";

export type ListEntry = { key: string; node: ReactNode };
type Shown = ListEntry & { leaving: boolean };

// motion-leave's time (--motion-slower) and a margin: where no animation runs (jsdom, a browser
// that skips it) the row is dropped after this instead of on `animationend`.
const LEAVE_MS = 500;

/**
 * The entries to show: `next` in its order, with each entry of `previous` that `next` no longer
 * has kept where it stood and marked as leaving. Each key appears once.
 */
export function mergeLeaving(previous: Shown[], next: ListEntry[]): Shown[] {
  const nextKeys = new Set(next.map((entry) => entry.key));
  const emitted = new Set<string>();
  const merged: Shown[] = [];
  let index = 0;
  const emitNext = (until?: string) => {
    while (index < next.length) {
      const entry = next[index++];
      if (emitted.has(entry.key)) continue;
      emitted.add(entry.key);
      merged.push({ ...entry, leaving: false });
      if (entry.key === until) return;
    }
  };
  for (const entry of previous) {
    if (emitted.has(entry.key)) continue;
    if (nextKeys.has(entry.key)) emitNext(entry.key);
    else {
      emitted.add(entry.key);
      merged.push({ ...entry, leaving: true });
    }
  }
  emitNext();
  return merged;
}

/**
 * A list whose removed rows leave (ADR-0032's `motion-leave`: they fade, then close up) instead of
 * vanishing. A leaving row keeps its last content, is hidden from assistive technology and can't
 * be reached, and is dropped once its animation ends. `empty` shows once no row is left, leaving
 * ones included; `focusFallback` takes the focus when the row that has it leaves, so a keyboard
 * user who handled a row isn't sent back to the top of the page. `as="li"` makes each row a list
 * item, for a list that is an `<ol>` or `<ul>` in the markup; `empty` is then shown as it is, so
 * it must be a list item too.
 */
export function LeavingList({
  entries,
  empty = null,
  focusFallback,
  as = "div",
}: {
  entries: ListEntry[];
  empty?: ReactNode;
  focusFallback?: () => HTMLElement | null;
  as?: "div" | "li";
}) {
  const [previous, setPrevious] = useState(entries);
  const [shown, setShown] = useState<Shown[]>(() =>
    entries.map((entry) => ({ ...entry, leaving: false })),
  );
  // Derived from the props during render (React's "storing information from previous renders").
  if (entries !== previous) {
    setPrevious(entries);
    setShown(mergeLeaving(shown, entries));
  }
  const drop = useCallback(
    (key: string) =>
      setShown((current) =>
        current.filter((entry) => !(entry.leaving && entry.key === key)),
      ),
    [],
  );
  if (shown.length === 0) return empty;
  return shown.map((entry) => (
    <Row
      key={entry.key}
      id={entry.key}
      leaving={entry.leaving}
      onGone={drop}
      focusFallback={focusFallback}
      as={as}
    >
      {entry.node}
    </Row>
  ));
}

function Row({
  id,
  leaving,
  onGone,
  focusFallback,
  as: Element,
  children,
}: {
  id: string;
  leaving: boolean;
  onGone: (id: string) => void;
  focusFallback?: () => HTMLElement | null;
  as: "div" | "li";
  children: ReactNode;
}) {
  // One ref type for either element: only HTMLElement's members are used.
  const row = useRef<HTMLDivElement & HTMLLIElement>(null);
  // Before the browser paints: an inert row's focus would otherwise drop to the page's body.
  useLayoutEffect(() => {
    if (leaving && row.current?.contains(document.activeElement))
      focusFallback?.()?.focus();
    // Only when the row starts leaving; a new fallback function each render changes nothing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leaving]);
  useEffect(() => {
    const element = row.current;
    if (!leaving || !element) return;
    // A native listener: React maps onAnimationEnd to a prefixed event where AnimationEvent is
    // missing. An animation of the row's own content bubbles up here too, and is skipped.
    const ended = (event: Event) => {
      if (event.target === element) onGone(id);
    };
    element.addEventListener("animationend", ended);
    const timer = setTimeout(() => onGone(id), LEAVE_MS);
    return () => {
      element.removeEventListener("animationend", ended);
      clearTimeout(timer);
    };
  }, [leaving, id, onGone]);
  return (
    <Element
      ref={row}
      data-slot="leaving-row"
      data-leaving={leaving ? "" : undefined}
      aria-hidden={leaving || undefined}
      inert={leaving || undefined}
      className={cn("grid", leaving && "motion-leave")}
    >
      <div className={cn("min-h-0 min-w-0", leaving && "overflow-hidden")}>
        {children}
      </div>
    </Element>
  );
}
