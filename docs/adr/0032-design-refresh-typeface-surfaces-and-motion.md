# ADR-0032: Design refresh — a modern sans typeface, expressive surfaces, richer motion

- Status: Accepted 2026-11-11 as to its direction (the owner's, after task 10.3: a more modern
  and "fancy" look, a modern typeface for headings and figures in place of the serif,
  transitions and animations where they fit; the deck and the logo are the starting point, not
  a template; approved by the owner after reading this ADR). The typeface, the surface
  treatments and the motion values were fixed in task 10.14 on the component page and picked
  by the owner on 2026-11-12, as ADR-0031's values were in 10.1: "Final values" below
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

## Final values (task 10.14, owner, 2026-11-12)

The owner's picks on the component page, each as recommended: Manrope for headings and
figures, Inter for the body, all three depth treatments, page transitions with React's
`<ViewTransition>`.

**Type.** Manrope (variable, weight 200 to 800) for headings and display figures, Inter
(variable, weight 100 to 900) for everything else and for the wordmark; the latin subset of
each through `next/font/google` in `frontend/src/app/layout.tsx`. Newsreader and Public Sans
are gone. What the check found, for the three candidates and Public Sans alike: ä ö å Ä Ö Å,
the euro sign, the minus sign and the no-break space are in the font; tabular figures are the
`tnum` feature and the default digits are proportional, so columns need `tabular-nums` as
before; SIL Open Font License 1.1 with no reserved font name, so the files may be bundled in
the Keycloak theme with the licence text beside them. `e2e/foundations.spec.ts` measures the
glyphs and the digit widths in the files as served.

The scale, as utilities in `globals.css` (`type-*`); headings and figures use these and no
size class:

| Step | Size | Line height | Tracking | Weight | Family | For |
| --- | --- | --- | --- | --- | --- | --- |
| `type-display` | 1.875 to 2.5 rem with the viewport | 1.05 | -0.03 em | 600 | Manrope | a headline figure, a hero's title |
| `type-display-fit` | as `type-display`, at most 18 % of its tile's width | 1.05 | -0.03 em | 600 | Manrope | a stat tile's figure: an amount can't break, so a narrow tile makes it smaller |
| `type-title` | 1.75 to 2.125 rem with the viewport | 1.15 | -0.025 em | 600 | Manrope | a page's h1 |
| `type-section` | 1.25 rem | 1.3 | -0.015 em | 600 | Manrope | a section's or a card's heading |
| `type-item` | 1 rem | 1.4 | none | 600 | Manrope | a row's heading |
| `type-body` | 1 rem | 1.55 | none | 400 | Inter | text, labels, values |
| `type-small` | 0.875 rem | 1.45 | none | 400 | Inter | secondary lines |
| `type-eyebrow` | 0.75 rem | 1.3 | 0.08 em, upper case | 600 | Inter | a tracked label above a title |

**Surfaces.** `CardHead` (an `IconTile`, the eyebrow, the title, what stands beside it); `Card`
with `highlighted` (the `--brand` border on `--brand-subtle`); `StepCircle` (a number, a check
when done); `StatTile` with the value in `type-display`, `tone="brand"` setting it in
`--figure` (the primary's values, so it passes on a card, the ground, `--muted` and
`--brand-subtle`); buttons are pills with a semibold label; a status chip has a faint ring of
its own colour.

**Depth.** All three treatments are used. Tokens in `globals.css`, light / dark:

| Token | Light | Dark | Used by |
| --- | --- | --- | --- |
| `--glow-brand` | `#9284D9` at 16 % | `#9284D9` at 22 % | `glow-header`, behind a header band, on the page ground only |
| `--glow-indigo` | `#262A60` at 6 % | `#4A3C9E` at 30 % | the same, its second glow |
| `--hero-from`, `-via`, `-to` | `#4A3C9E`, `#262A60`, `#161826` | the same | `surface-hero`; text `#FFFFFF`, secondary `#D2CEFD` |
| `--surface-float` | `#FFFFFF` at 84 % | `#30323A` at 95 % | `surface-float`: a floating layer with any text (the popover); on `--popover`'s colour |
| `--surface-bar` | `#FFFFFF` at 66 % | `#292B31` at 88 % | `surface-bar`: the logo and a title only (the mobile top bar, a sheet's header) |
| `--border-brand` | `#B9B0EA` | `#5F55A0` | `lift-brand`: a card that is a link, under the pointer |
| `--shadow-brand` | `#5B4BB7` at 22 % | `#9284D9` at 20 % | the same, in `--elevation-brand` |

Both floating grounds blur what is behind them by 16 px (no saturation, which the test
couldn't model); without `backdrop-filter` they are the solid popover or card. The token test
composites each over every fill a page has (the grounds, the brand and state fills, the text
colour of the user's chat bubble and the hero's stops) and each glow stop over the ground, the
two glows together in the order `glow-header` paints them (indigo on top), and checks the text
on it.

**Motion.** `--motion-slower` 400 ms and `ease-enter` `cubic-bezier(0.16, 1, 0.3, 1)` join
ADR-0031's three steps. Utilities: `motion-enter` (a fade and 12 px of travel, 400 ms),
`motion-stagger` (the children in order, 40 ms apart, the sixth and later together: done
within 600 ms), `motion-lift` (2 px and the next shadow step, 180 ms), `motion-reveal`
(unfolding from the top edge, 400 ms), `motion-tips` on the logo's `animated` mark (the entrances fill `backwards` only, so nothing
stays transformed after it has run) (the four
tips 60 ms apart, 400 ms each). Between pages: `PageTransition` in a `template.tsx` (the old
content fades out in 120 ms, the new fades in and rises 8 px in 240 ms after it) and
`SharedElement` (one object moving and resizing into its page, 400 ms); the shell, which has
no transition name, doesn't move. With `prefers-reduced-motion: reduce` every keyframe above
is its fade only and a shared element cross-fades in place.

Changes against the decision above, each approved with the plan or with the page:
- The scale has a seventh step, `type-item`, for a row's heading: 17 headings were set at 15,
  16 or 18 px in the body family, and without a step of their own a test couldn't tell them
  from a size written by hand (owner, 2026-11-11, with the plan).
- The translucent ground is two tokens. With secondary text and links on it, the contrast
  rule allows no less than 84 % (light) and 95 % (dark) opacity over the darkest and lightest
  fills a page has, which leaves little of the blur; a bar that holds only the logo and a
  title in the text colour can go to 66 % in the light theme. In the dark theme the wordmark's
  "AI" holds it at 88 %. The opacities were raised after the review found the user's chat
  bubble and the hero missing from the fills.
- The light theme's glow is weaker than the dark one's: where the two glows overlap,
  secondary text must still reach 4.5:1 on the lightened ground.
- `<ViewTransition>` goes in a `template.tsx`, not in the layout: a layout persists across
  navigations, so nothing enters or leaves there (the installed Next.js's guide says the same
  of pages). The `react` package doesn't export `ViewTransition`; the React that the App
  Router bundles does. `PageTransition` and `SharedElement` render their content unchanged
  where it is missing, which is also what the unit tests see.
- Buttons became pills: the task's "in the new shape", approved with the page.

Added in task 10.15 (the shell and Now in the new look; owner, 2026-11-12, with the plan), each
in `globals.css` with its fade-only form in `reduced-motion.css` and on the component page:
- `motion-leave`: a row going from a list fades, then its space closes (400 ms, the grid row
  collapsing); `LeavingList` in `components/ui/leaving-list.tsx` keeps a removed row where it
  stood, inert and hidden from assistive technology, until its animation ends (or 500 ms
  without one). Now's attention list uses it.
- `motion-pop` and `motion-grow`: a step of the guided start completing, the brand moment
  named above. The step's circle pops in with a brand ring (`StepCircle moment`), its part of
  the progress bar grows to full. Once per step: the browser keeps the steps it has shown done
  (`localStorage`, step names only, cleared on sign-out; `lib/start-record.ts`). When the last
  step completes the start shows one visit more, finished, where this browser saw it open.
- `PageHeader band`: the page's header band. The shell paints `glow-header` on its content
  area (`main`) when a band is in it, so the glow fades out on its own instead of ending at
  the header's edge. Now uses it; each later screen decides in its own task.

Tests: `frontend/src/app/type-and-motion.test.ts` fails on a serif family, on a heading or a
`type-*` class list with a size class, on `font-heading` set by hand, and on keyframes or a
written-out animation outside `globals.css` and `reduced-motion.css`;
`design-tokens.test.ts` has the pairs above; `e2e/foundations.spec.ts` finds every utility
and the page transition moving without the preference and only fading with it.

Known limits, found in the task:
- A `template.tsx` remounts only when its own child segment changes (the installed Next.js's
  template docs; inferred, not run). `(app)/template.tsx` therefore animates between the app's
  sections but not between a list and its item (`/documents` to `/documents/[id]`). A screen
  task that wants that, and the shared element ADR-0032 names for it, adds a template at the
  list's segment (10.4; 10.15 left Now's latest documents opening without one, as the
  template belongs to Documents).
- After a client navigation the document has no title until the page transition has run
  (about 400 ms in `next dev`; on a production build only on the first navigation, about 23
  frames), and Next's route announcer then announces the page's h1 instead of its title. The
  Playwright stories wait for the title before axe and fail if it never comes.
