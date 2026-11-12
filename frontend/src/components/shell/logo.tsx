import { cn } from "@/lib/utils";

/*
 * The logo, docs/design/logo/rAIndeer-logo.svg (the owner's drawing): the head and antlers as
 * strokes in the theme's text colour, the antler tips as dots in the brand colour. The paths are
 * the file's; the view box is cropped to the drawing so the mark sizes by its own height.
 */
const strokes = [
  "M46 54 L41.8 40 L40.5 26.5",
  "M43.9 47 L31.5 40.5",
  "M54 54 L58.2 40 L59.5 26.5",
  "M56.1 47 L68.5 40.5",
  "M37.6 59 L26 53.5",
  "M62.4 59 L74 53.5",
  "M37 56 L63 56 L59 76 L50 86 L41 76 Z",
];
const tips: [number, number][] = [
  [40.5, 26.5],
  [31.5, 40.5],
  [59.5, 26.5],
  [68.5, 40.5],
];

/**
 * The mark alone. With `title` it is an image with that name; without, decoration. `animated`
 * lights the antler tips in turn once, when the mark appears: a brand moment for the landing
 * page, the sign-in and the first load, never for a working screen (ADR-0032).
 */
export function LogoMark({
  className,
  title,
  animated = false,
}: {
  className?: string;
  title?: string;
  animated?: boolean;
}) {
  return (
    <svg
      viewBox="16 21 68 68"
      className={cn("size-8 shrink-0", className)}
      {...(title
        ? { role: "img", "aria-label": title }
        : { "aria-hidden": true })}
    >
      <g
        className="fill-none stroke-current"
        strokeWidth={4.2}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {strokes.map((d) => (
          <path key={d} d={d} />
        ))}
      </g>
      <g className={cn("fill-brand", animated && "motion-tips")}>
        {tips.map(([cx, cy]) => (
          <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r={4.2} />
        ))}
      </g>
    </svg>
  );
}

/**
 * The name as live text, the "AI" in --wordmark-ai: the brand colour in the dark theme, its darker
 * step in the light one. The typeface is `--font-wordmark`, Inter (owner, 2026-11-11).
 */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "font-wordmark text-2xl leading-none font-medium tracking-[-0.02em]",
        className,
      )}
    >
      r<span className="text-wordmark-ai">AI</span>ndeer
    </span>
  );
}

/** The mark and the name side by side, as in rAIndeer-logo-with-text.svg. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark />
      <Wordmark />
    </span>
  );
}
