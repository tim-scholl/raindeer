# ADR-0032: Design refresh — a modern sans typeface, expressive surfaces, richer motion

- Status: Proposed (the direction is the owner's, 2026-11-11, after task 10.3: a more modern and
  "fancy" look, a modern typeface for headings and figures in place of the serif, transitions
  and animations where they fit; the deck and the logo are the starting point, not a template.
  The typeface, the surface treatments and the motion values are fixed in task 10.14 on the
  component page, as ADR-0031's values were in 10.1)
- Date: 2026-11-11

## Context

ADR-0031 gave the app the brand's palette, two themes and short functional motion, and kept
the prototype's type: Newsreader, a serif, for headings and display figures over Public Sans.
After tasks 10.1 to 10.3 the owner finds the colours right and the look still too traditional:
the serif headings and figures read as a document, not as a current product, and the surfaces
are flat cards with a border.

What the code has today (read 2026-11-11):
- Headings and display figures take one token, `--font-heading` (Newsreader), used through the
  `font-heading` class in 24 files; the body is `--font-sans` (Public Sans); Inter 500 is
  loaded for the wordmark only. All three come from `next/font/google` in
  `frontend/src/app/layout.tsx`.
- Motion: three durations (120, 180, 240 ms), two easings, `tw-animate-css`; the side bar's
  indicator moves; reduced motion is `reduced-motion.css` and a Playwright check.
- The installed Next.js (16.3.6) documents React's `<ViewTransition>` as working in the App
  Router without configuration (`node_modules/next/dist/docs/01-app/02-guides/view-transitions.md`).
  Not tried in this app yet.

What the deck does that the app doesn't: one sans for everything, large light titles under a
small tracked label, an icon on a tinted rounded square at the head of a card, large figures
in the brand colour, a highlighted card with a brand border on a purple-tinted ground, numbered
circles for steps, an indigo ground for section breaks. Its typeface is Arial (the PPTX
theme), which is the deck's default and not a choice worth copying; the logo's wordmark is
Inter.

ADR-0031 limits motion to 120 to 240 ms and to a press, a hover lift, a drawer, a list
entering and a skeleton. Page transitions, staggered entrances and a brand moment don't fit
that wording, so this ADR amends it instead of stretching it.

## Decision

This ADR amends ADR-0031's "Type and numbers" and "Motion" and adds to its "Density and
emphasis". The palette, the contrast rule, the themes and the rule that no colour is written
outside the tokens stay as they are.

**Type.**
- Newsreader is retired. Headings and display figures are set in a modern sans; no serif is
  left in the app. The exports (PDF, DOCX) and the emails keep their own type.
- The typeface is the owner's pick on the component page, from candidates rendered with the
  app's own headings, amounts and dates in fi, sv and en, in both themes:
  - A (recommended): Manrope for headings and figures over Inter for the body. Geometric and
    open, with clear numerals; the wordmark and the body share one family.
  - B: Space Grotesk for headings and figures over Inter. The most distinctive of the three;
    its numerals are unusual, which matters where amounts are the content.
  - C: Inter throughout, with tighter tracking at display sizes. The closest to the logo and
    the calmest; the least change.
  The task may add a candidate if one of these fails a check below.
- The body moves from Public Sans to Inter with A, B and C (one family with the wordmark, and at
  most two families loaded where there are three today). Keeping Public Sans for the body is the alternative the page
  also shows.
- A candidate qualifies only if it has ä, ö, å, the euro sign and tabular figures (ADR-0031's
  number utility needs them), is available through `next/font/google`, which the app already
  uses, and has a licence that allows bundling its files in the Keycloak theme (ADR-0030,
  task 10.10). A new typeface is a new font, so the pick is the owner's approval.
- A type scale as tokens: display, title, section, body, small and the eyebrow (a small
  tracked label above a title), each with its size, weight, line height and tracking. Screens
  use the scale instead of their own size classes on headings.
- Display figures (a stat tile's value, a countdown, a headline amount) are set large in the
  heading typeface. They may take the brand hue only through a token that passes ADR-0031's
  contrast rule on its ground.

**Surfaces and emphasis.**
- Cards get a head: an icon on a tinted rounded square, the eyebrow, the title. One highlighted
  variant (the next step, the selected entry): a brand border on the brand-subtle ground.
  Numbered circles for steps. The shared components carry these; screens don't rebuild them.
- Depth beyond the three shadow steps, each as a token and each shown on the component page
  for the owner's pick, none assumed:
  - a soft brand glow or gradient (the brand purple into the deck's indigo) behind a page's
    header band and on hero areas (landing page, sign-in, welcome);
  - a translucent, blurred ground for layers that float over content (the mobile top bar, the
    popover, the sheet's header);
  - a brand-tinted border and lift on hover for cards that are links.
- Text over a gradient or a translucent ground passes ADR-0031's contrast rule at the weakest
  point of what can be behind it; the token test checks the stops. Where that can't be shown,
  the ground behind text is solid.
- Decoration never carries meaning, and a state is still never told by colour alone.

**Motion.**
- Motion may be expressive where it explains a change or marks a moment, and stays short where
  it answers an action:
  - answering an action (press, hover, toggle, a menu): 120 to 240 ms, as before;
  - entering and moving (a page's sections arriving in order, a card expanding, a row leaving
    a list, a bar growing to its value, the timeline's today line): up to 400 ms an element,
    a staggered group done within 600 ms;
  - between pages: a cross-fade of the content area, and a shared element where one object
    opens into its page (a document's card into the document), with React's `<ViewTransition>`
    if task 10.14 finds it works on the installed Next.js; plain CSS entrances otherwise;
  - brand moments, once each and never on a working screen: the logo's antler tips lighting
    in turn on the landing page, the sign-in and the first load; a step of the guided start
    completing.
- No amount, date or count animates through values it doesn't have: a figure appears (a fade
  or a slide), it doesn't count up. A number on the screen is always the engine's
  (AGENTS.md rule 1), also for 300 ms.
- Nothing loops except a loading state (skeleton, spinner). Nothing delays an action: input
  works while an entrance runs. No parallax, no scroll-jacking; a scroll-driven reveal on the
  landing page only as an enhancement that shows the content at once without support.
- Still CSS and what the manifest has; React's `<ViewTransition>` comes with the installed
  React and Next.js and adds no package. An animation library stays out; one that a task
  finds it needs is the owner's approval.
- `prefers-reduced-motion: reduce` leaves opacity changes only, as before. The rule and its
  test are extended to the view transition pseudo-elements and to every new keyframe.
- The motion tokens grow by a slower step and an entrance easing; a small set of named
  utilities (enter, stagger, lift, reveal) is what screens use, so no screen writes its own
  keyframes.

**Reference.**
- The component page shows the type scale, the surface variants and every motion utility with
  a replay control, in both themes. With ADR-0031 it stays the visual reference.

## Consequences

- Every heading and figure changes width: the screens done in 10.1 to 10.3 are checked again
  for overflow at 360 px and their screenshots are retaken.
- Moving the body to Inter reflows every text; the same check covers it.
- The Keycloak theme (task 10.10) bundles the chosen typeface's files.
- More motion means more to turn off: the reduced-motion test grows with every utility, and a
  utility without its reduced form fails it.
- Page transitions touch the shell's layout; the Playwright stories must not wait on them
  (they run with reduced motion or wait for the content, not for a time).
- Gradients and translucent grounds make contrast depend on what is behind; the token test
  gets cases for them, and the fallback is a solid ground.
- The screens still to come (10.4 to 10.12) are built once, in the refreshed look.

## Alternatives considered

- Restyling at the end of the phase (in 10.13): nine screens built in a look that is then
  replaced, and their screenshots signed off twice.
- Reopening task 10.1: it is done and accepted; a done task isn't a place for new scope.
- The deck's Arial, or a system font stack: nothing to load, and the look the owner wants to
  leave.
- Keeping the serif for figures only: the figures are what the owner named.
- Count-up animations for amounts and countdowns: numbers on the screen that no engine
  computed, and noise for a screen reader.
- An animation library now: a dependency before a task has shown that CSS and view
  transitions don't reach.
