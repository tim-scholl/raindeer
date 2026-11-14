# Phase 10 — UI redesign

Goal: the app the owner wants to show. One design system in the brand's colours with a light and
a dark theme, a modern sans typeface and motion that explains what changes (ADR-0032, added
2026-11-11 after task 10.3); every main screen reorganised so it gives an overview at a glance
instead of a list of cards; a dashboard that leads a new user through the first steps; a real
timeline; a public landing page; and a sign-in and sign-up in the brand design. No new product
feature: the screens show what the views already serve, plus past events on the timeline.
Spec: the owner's review of the running app (2026-11-11, seven screenshots; "Findings from
planning" below); `docs/product-concept.md` → Design principles, User flow; the progress-review
deck (October 2026) for the colours; `docs/design/prototype/` for the screens' first design.
This phase isn't in `docs/implementation-plan.md`'s original list; it is added there under
"Revised order" (2026-11-11).
Decisions: ADR-0030 (landing page, themed Keycloak sign-in, self-registration) and ADR-0031
(palette, themes, type, motion), both proposed 2026-11-11; ADR-0032 (the design refresh:
typeface, surfaces, richer motion; amends ADR-0031's type and motion), proposed 2026-11-11
after task 10.3; ADR-0026 (session, proxy, client,
i18n; ADR-0030 opens `/`), ADR-0010 (first sign-in registers the user), ADR-0016 (employment
services letters and receipts are classified, not extracted), ADR-0024 (claims, value slots,
citations), ADR-0027 (demo clock, replayed intake and agents).

Branch: `phase-10/ui-redesign`, from `phase-6/rules-scenarios` (Benefits and What if as phase 6
left them); rebased or merged onto `main` once phase 6's pull request is in.

Working mode (owner, 2026-11-11): one task per session, each with the owner's look at the
result. Read from "Yes, one session" as the recommended option; if one orchestrated run was
meant, the file is converted before the first task. Every session: plan, approval, tests,
implementation, screenshots, the owner's review, one commit.

## Decisions from planning (owner, 2026-11-11)

- Keycloak stays the identity provider, with a custom look (ADR-0030).
- Self-registration is turned on: the site isn't deployed and the demo starts at sign-up.
- The logo is the deck's drawing: a reindeer head outline with antlers ending in purple dots.
  The owner's files are in `docs/design/logo/` (`rAIndeer-logo.svg`, the mark, and
  `rAIndeer-logo-with-text.svg`, the mark with the wordmark; added 2026-11-11). The antlers on
  blue in `frontend/public/icons/icon.svg` are not the logo and are replaced in task 10.1.
  What the files fix and what the app derives from them:
  - The files are drawn for a dark ground: strokes `#E9E9ED`, dots `#9184D9`. In the app the
    strokes follow the theme's text colour and the dots take the brand token.
  - The dots are `#9184D9`, one step off the accent the owner gave (`#9284D9`). The app uses
    the one token, `#9284D9`; the difference can't be seen.
  - The lockup's wordmark is SVG text in Inter, which the app doesn't load, so as an image it
    would fall back to another typeface. The app takes the mark from the file's paths and sets
    the wordmark as live text, the "AI" in the brand colour. Task 10.1 shows it in Public Sans
    (the app's typeface) and in Inter (the lockup's; a new font, the owner's approval) for the
    owner to pick.
- The timeline gets past events from the API: decisions and received documents (task 10.7).
- A dark theme is part of the phase.
- `#9284D9` is the accent; the deck gives the rest of the palette. It reaches 3.2:1 on the
  light card and 2.85:1 on the paper ground, so in the light theme it can't carry text or white
  labels; ADR-0031 has the numbers and the rule.

Open, each with a recommendation, decided in the task named:
- The light theme's ground: the warm paper or a cooler neutral. Both on the component page;
  the owner picks (10.1). Decided 2026-11-11: the cool neutral (`#F3F3F8`, white cards).
- Pictures of the product on the landing page: cards built from the app's own components with
  the synthetic TEST persona's values, marked "Example" (recommended), or no values at all
  (10.9; AGENTS.md rule 1). Decided 2026-11-13 (owner, with 10.9's plan): the cards with the
  TEST persona's values, marked "Example".
- The email address as the username at registration (recommended, ADR-0030), or a separate
  username (10.10).

## The design refresh (owner, 2026-11-11, after task 10.3)

The owner's look at 10.1 to 10.3: the colours are right, the look is still too traditional.
Asked for: a more modern and "fancy" look, a modern typeface for headings and figures in place
of the serif, transitions and animations where they fit. The deck and the logo are the
starting point, not a template; other typefaces are welcome.

- Where it goes: a new task, 10.14, run next, before 10.4. The type, the surfaces and the
  motion live in the tokens and the shared components, so changing them before the nine
  screens still to come means each is built once. 10.1 isn't reopened (done and accepted);
  the shell and Now (10.2, 10.3) are brought to the new look inside 10.14, which also makes
  them the proof of it. The task keeps the number 10.14 so no reference to 10.4 to 10.13 in
  the ADRs, `STATUS.md` and the owner checklist changes; it stands in this file where it runs.
  Split before it started (owner, 2026-11-11, with 10.14's plan): the shell and Now part is
  task 10.15, run after 10.14 and before 10.4.
- What changes for the other tasks: the screen rule gains two lines (below); 10.4 to 10.6,
  10.8, 10.9, 10.11 and 10.12 depend on 10.14; 10.9, 10.10 and 10.13 gain a bullet each.
- ADR-0032 (proposed) has the decision; it amends ADR-0031's type and motion and leaves its
  palette, contrast rule and themes.

Open, each with a recommendation, decided in 10.14 on the component page:
- The typeface for headings and figures: Manrope (recommended), Space Grotesk, or Inter
  throughout; the body in Inter (recommended) or still Public Sans.
- Which of the depth treatments are used: the brand glow or gradient behind headers and hero
  areas, the blurred translucent ground for floating layers, the brand-tinted hover.
  Recommended: all three, sparingly, with a solid ground wherever contrast can't be shown.
- Page transitions with React's `<ViewTransition>` (recommended if it works on the installed
  Next.js; no new package) or CSS entrances only.

## Findings from planning

- "This type of document isn't supported yet" on the receipt and the employment services
  letter is by design: ADR-0016 has both classified and not extracted, ending `failed` with
  `unsupported_type`. The screen is what misleads: "Couldn't be read" and a "Try again" that
  would end the same way (`document_actions` offers the retry for every failed document).
  Task 10.4 changes the wording and the offer. Reading these two types is intake work (specs,
  models, prompts, evals) and not part of this phase; parked in `STATUS.md`.
- The digits that look like another typeface: `globals.css` sets `tabular-nums` on the whole
  document. The explanation's headline is also set in Newsreader over a Public Sans body, and
  the mode's first sentence repeats it. Tasks 10.1 and 10.5.
- The "N" at the bottom left is the Next.js development indicator, shown by `next dev` only.
  `devIndicators: false` in `next.config.ts` (the option is in the installed Next.js 16.3.6).
  Task 10.1.
- The timeline view serves deadlines, obligations and draft replies only
  (`backend/src/raindeer/queries/timeline.py`: "Decisions and payments are not on it yet"),
  which is why the screen dropped the prototype's lanes. Tasks 10.7 and 10.8.
- The session keeps no ID token (ADR-0026), so the shell has the user's name only if
  `GET /v1/me` serves it. Task 10.2 checks; a user menu without a name is fine.
- The end-to-end stories find Keycloak's fields by label and the demo's agent answers are
  replayed by request. A screen task must not change a model request; a changed label means a
  changed spec in the same task.

## The screen rule

Every task that changes a screen also, without saying so again:
- keeps what the screen can do: every action, every value's origin and every citation stays
  reachable (AGENTS.md rule 7), by keyboard too;
- works at 1280 and 360 px, in the light and the dark theme, with axe reporting no serious
  violation in each of the four;
- updates the Vitest tests of the components it changes and the Playwright stories that visit
  the screen;
- puts every new or changed text in fi, sv and en and lists it in the task's Notes for the
  owner's sign-off;
- from 10.14 on: uses the type scale, the card heads and the motion utilities of ADR-0032 and
  writes no keyframes or heading sizes of its own; its sections enter in order, what opens or
  leaves is animated, and no amount, date or count animates through values it doesn't have;
- from 10.14 on: is checked with `prefers-reduced-motion: reduce` as well (only opacity
  changes), and its Playwright story waits for content, never for an animation's time;
- changes no API request the demo story makes, unless the task says so;
- saves screenshots as `docs/tasks/screenshots/10.M-<screen>-<desktop|mobile>-<light|dark>.png`
  and waits for the owner's look before the task is closed;
- ends with `just lint test` green.

## Phase done when

- [x] The Aleksi story passes twice in a row on `just demo-up`, starting on the landing page,
  with every model answer replayed (10.13a, again in 10.13b: twice in each Playwright project)
- [x] A sign-up story passes in Playwright: landing page, create an account, the deal screen,
  onboarding, Now's guided start, a first document uploaded (`sign-up.spec.ts`, 10.13a and 10.13b)
- [x] axe reports no serious violation on every page and dialog the stories visit, at 1280 and
  360 px, in the light and the dark theme (`check()` in `e2e/support.ts`, 10.13a)
- [x] The contrast test over the design tokens passes (ADR-0031's rule, both themes)
  (`design-tokens.test.ts`)
- [x] No colour is written in `frontend/src` outside `globals.css` and `manifest.ts` (a test)
  (`colour-literals.test.ts`)
- [x] With `prefers-reduced-motion: reduce` no transition or animation runs but opacity (a test),
  page transitions and every motion utility of ADR-0032 included (`foundations.spec.ts`; both
  stories in the `reduced-motion` project)
- [x] No serif is left in the app, and no screen sets a heading's size or a keyframe outside
  the type scale and the motion utilities (a test) (`type-and-motion.test.ts`)
- [x] `just lint test` green; `backend/openapi.json` and the generated client in step
  (`test_openapi.py`; `just lint` checks `schema.d.ts`)
- [x] ADR-0030, ADR-0031 and ADR-0032 accepted; the owner signed off the new texts in fi, sv and en and
  the screenshots of every screen

---

## 10.1 Design foundations: tokens, themes, type, motion, component page
Status: done
Depends on: owner: review ADR-0031
Suggested model: opus high

- The tokens of ADR-0031 in `globals.css`: the brand colour, the primary per theme, the four
  states, elevation, radius, spacing and motion; the dark theme; the two candidates for the
  light ground side by side on the component page.
- The theme: a cookie the root layout reads (next to the locale's), `color-scheme`, the system
  as default; a theme switch component, placed by 10.2 and 10.12.
- Type: the document-wide `tabular-nums` removed; a utility for columns of numbers, applied
  where numbers align today (the What if month tables, the calculation trace, Benefits).
- Shared components every later task uses: card, stat tile, status chip, badge, empty state,
  skeleton, segmented control, page header; the button's press, hover and pending states.
- A component page at `/styleguide`, in development only (404 in a production build): every
  token and component in both themes.
- The logo from `docs/design/logo/` as components: the mark from the file's paths, in the
  theme's colours, and the wordmark as live text with the "AI" in the brand colour, in the
  two typefaces for the owner's choice. The app icon, the PWA icons and the manifest's colours
  rebuilt from the mark.
- `devIndicators: false`.

Files: `frontend/src/app/globals.css`, `frontend/src/app/layout.tsx`,
`frontend/src/lib/theme/`, `frontend/src/components/ui/`, `frontend/src/components/shell/`,
`frontend/src/app/styleguide/`, `frontend/next.config.ts`, `frontend/public/icons/`,
`frontend/src/app/manifest.ts`, `docs/design/logo/` (read only).

Done when:
- [x] A test reads the token values and checks ADR-0031's contrast rule for every pair in use,
  in both themes
- [x] A test fails on a colour written in `frontend/src` outside `globals.css` and `manifest.ts`
- [x] A test checks that reduced motion leaves only opacity transitions
- [x] The theme follows the system without a cookie and the cookie when set, rendered by the
  server (no flash on reload; a Playwright check)
- [x] The existing Playwright stories pass in the light theme; no number in running text is
  tabular, and the tables named above still align
- [x] The development indicator is gone from `pnpm dev`
- [x] The mark and the wordmark are legible on both themes' grounds and at 16 px (the
  favicon); the old antler icon is in no file the app serves
- [x] The owner picked the light ground and the wordmark's typeface and approved the component
  page (date in Notes);
  ADR-0031 carries the final values and is accepted

Notes:
- Done 2026-11-11 on `phase-10/ui-redesign`. The owner picked the cool neutral ground, Inter for
  the wordmark and the primary's step for the wordmark's "AI" in the light theme, and approved
  the component page (2026-11-11); ADR-0031 accepted with its final values ("Final values").
- Evidence: `src/app/design-tokens.test.ts` (ADR-0031's rule over every pair in use, both
  themes), `src/app/colour-literals.test.ts` (hex, colour functions, Tailwind palette classes and
  SVG paints outside `globals.css` and `manifest.ts`; tests and the generated API schema are
  exempt), `e2e/foundations.spec.ts` (the server-rendered theme with JavaScript off, with and
  without the cookie; the switch; reduced motion leaves only opacity, with a control that finds
  motion without the preference; tabular figures in columns only; no development indicator; axe
  at 1280 and 360 px in both themes), `e2e/what-if.spec.ts` (the month table tabular, the
  headline not). `just e2e` 18 / 18 on the local stack (the five stories in the light theme and
  the foundations spec); `just lint test` green (backend 8177, frontend 437). Screenshots: `docs/tasks/screenshots/10.1-styleguide-{desktop,mobile}-{light,dark}.png`.
- The deck's exact colours come from its PPTX theme on `origin/doc/progress-review` and the
  rendered PDF: ground `#161826`, card `#292B31` (ADR-0031).
- Changes from the plan, approved with the page: the dark primary is `#A89DE3` (the brand reaches
  only 4.40 on the deck's card as link text); the wordmark's "AI" has its own token,
  `--wordmark-ai`; `--input` raised to 3:1 (the old `#CFCABD` was 1.45, WCAG 1.4.11); the
  destructive button uses the danger tint; the sheet's overlay is a token.
- How: the tokens are `light-dark()` pairs declared on `:root` and on every `[data-theme]`
  element, because Tailwind's CSS pipeline (Lightning CSS) turns `light-dark()` into variables
  that resolve where declared. Reduced motion is its own file, `reduced-motion.css`, imported
  after `globals.css`: Tailwind writes its theme keyframes at the end of `globals.css`, and the
  later keyframes win. `/styleguide` is outside the sign-in proxy (no data; 404 in production).
- Numbers: `tabular-nums` moved from `Amount` and the single values (Your file, a document's
  facts, the review form, the provenance drawer, the What if headline) to the columns: the What
  if month tables, the trace's values (unchanged) and Benefits' reproduction rows (the decision's
  amount above ours).
- Icons: `frontend/scripts/build-icons.mjs` reads the mark from `docs/design/logo/rAIndeer-logo.svg`
  and renders `public/icons/` with Playwright's Chromium (no new dependency); the favicon's
  strokes are 1.35 times the file's so it holds at 16 px. `icon.svg` had been deleted from the
  working tree before this session's changes (not by this task); it is rebuilt.
- New texts for the owner's sign-off (`shell.json`, `theme`): label "Appearance" / "Ulkoasu" /
  "Utseende"; "Light" / "Vaalea" / "Ljust"; "Dark" / "Tumma" / "Mörkt"; "System" /
  "Järjestelmä" / "System". The component page's own labels are English (development only).
  Signed off by the owner 2026-11-11, approved as written.
- The theme switch is not placed yet: 10.2 (user menu) and 10.12 (Settings).

## 10.2 App shell: side bar, logo, user menu, mobile bar, page headers
Status: done
Depends on: 10.1
Suggested model: sonnet high

- The side bar with the mark and the wordmark, an active indicator that moves, and counts on
  the entries that need the user (documents to review, drafts needing action, open deadlines),
  from `GET /v1/now` and `GET /v1/documents` as the screens already query them.
- A user menu at the foot in place of the bare sign-out: Your file, Settings, the theme, sign
  out (still a form POST, ADR-0026); the name only if `GET /v1/me` serves one.
- An icon rail between 768 and 1023 px; the mobile bar and its "More" sheet in the new design,
  with a top bar carrying the mark.
- The page header (title, lead, actions) on every screen; skeletons in place of the "Loading…"
  lines at the shell's level.

Files: `frontend/src/components/shell/`, `frontend/src/app/(app)/layout.tsx`,
`frontend/src/messages/*/shell.json`.

Done when:
- [x] The screen rule holds for the shell on Now, at 1280, 900 and 360 px
- [x] The counts match the views in a component test; a count of zero shows nothing
- [x] Skip link, focus order and `aria-current` as before (the existing shell tests, extended)
- [x] Sign-out still passes the Origin check (the sign-in story)

Notes:
- Done 2026-11-11 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off the
  new texts below as written (2026-11-11). Plan approved by the owner as proposed:
  Your file and Settings moved from the side bar into the user menu; no new leads (each
  screen's own task writes its lead; existing intro lines became the header's description);
  the mobile bar keeps Now, Documents, What if, Drafts and More; `/styleguide` shows the shell's
  parts closed (open popovers render outside the themed panels, so they are checked on Now).
- What it is: `src/components/shell/app-shell.tsx` (one `<nav>` in every layout: a top bar with
  the logo and the mobile bar below 768 px, an icon rail with labels under the icons from 768 px,
  the side bar with the wordmark from 1024 px), `user-menu.tsx` (a Radix Popover, not a menu: the
  theme switch is a radio group a menu's arrow keys would take over), `nav-link.tsx`,
  `nav-items.ts`, `use-nav-counts.ts`, `page-skeleton.tsx`; `src/components/ui/popover.tsx`
  (shadcn source on the installed `radix-ui`, no new package). The side bar's indicator is
  measured onto the current entry in a layout effect and moves with a transform (180 ms); with
  reduced motion it jumps (`reduced-motion.css`). Its brand bar shows from 1024 px only (in the
  rail it overlapped the label).
- Counts: documents with status `extracted` (`GET /v1/documents`), `drafts_needing_action` and
  `open_deadline_count` (`GET /v1/now`), under the screens' own query keys, so the cache is shared
  and every command's invalidation refreshes them. A count is a badge in the primary fill (the
  brand tint was too faint on the light side bar), and its words reach screen readers through
  `aria-describedby` to a hidden span, so the link names stay "Documents" and so on. On a phone
  the timeline's count is behind "More": a dot on the tab and the same description. Every (app)
  page now also requests those two views; no request of the demo story changed shape, and no
  model request is involved.
- `GET /v1/me` (`MeView`) serves no name, so the menu's trigger says "Account". On Your file and
  Settings no entry in the open navigation is current, so the Account trigger (and More on a
  phone) carries `aria-current="page"` (from the review).
- Page headers: `PageHeader` on every (app) screen (Now, Benefits, Timeline, Documents and a
  document, What if, Drafts and a draft, a decision, Your file, Settings, onboarding's questions
  and checklist). It gained `eyebrow`, a short line above the title (Now's and the timeline's
  date, a decision's authority, a draft's letter language), and lost its bottom padding: the
  screens' own gap spaces it, the padding doubled it. `/welcome` and `/auth/error` are outside
  the shell (10.10, 10.12). `PageSkeleton` replaced the screen-level "Loading…" lines; it keeps
  `role="status"` and the text for screen readers. The loading lines inside widgets (chat, the
  review form, What if's form) stay.
- Evidence: `src/components/shell/app-shell.test.tsx` (entries and `aria-current` in fi, sv and
  en; skip link, then the navigation, then main; counts 1, 2 and 3 against served views and none
  for zero; Account and More current on `/settings` and `/your-file`; the user menu's and the
  sheet's contents, sign-out as a POST to `/auth/logout`, Escape returning focus; axe with each
  open; `PageSkeleton`), `src/components/ui/ui.test.tsx` (the eyebrow), `e2e/shell.spec.ts` (Now at
  1280, 900 and 360 px in both themes: the layout per width, axe with the menu or sheet closed
  and open, no overflow; the skip link; the indicator moving to Documents). `aleksi.spec.ts` and
  `sign-in.spec.ts` open the user menu before Your file, Settings and Sign out. `just lint test`
  green (backend 8177, frontend 446). `just e2e` 21 / 21 on the local stack (the demo stack,
  `just demo-up`). Screenshots: `docs/tasks/screenshots/10.2-{now,styleguide}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Fixed: the zero-count test now waits for a
  positive signal; the current state of Account and More; tests for the eyebrow and
  `PageSkeleton`; `aria-busy` dropped from the skeleton (it can hold back the announcement);
  the indicator no longer slides in from a stale position after Your file or Settings. Left: the
  component page's two account previews hold real sign-out forms (development only).
- Two fixes outside the shell that `just e2e` called for:
  - `components/review/review-form.tsx`: the review's "Review saved." set `done` through
    `mutate`'s `onSuccess`, which React Query drops when the form has unmounted. `useCommand`
    awaits the invalidation of every view first, and the document's own refetch (now `reviewed`)
    replaces the form; with the shell's two views to refetch as well, the invalidation ended after
    that, so the line never showed (`documents.spec.ts` failed every time). Now
    `mutateAsync(...).then(onDone)`, as `decisions/[id]/explanation.tsx` already does.
  - `e2e/foundations.spec.ts`: the component page has three theme switches now (its header's and
    the two account previews), so the switch test takes the header's.
- New texts for the owner's sign-off (`shell.json`):
  - `account`: "Account" / "Tili" / "Konto"
  - `close` (the sheet's close button): "Close" / "Sulje" / "Stäng"
  - `counts.documents`: "{count} to review" / "{count} tarkistettavana" / "{count} att granska"
  - `counts.drafts`: "1 needs action", "# need action" / "{count} odottaa toimiasi" /
    "{count} väntar på dig"
  - `counts.timeline`: "1 open deadline", "# open deadlines" / "1 avoin määräaika",
    "# avointa määräaikaa" / "1 öppen tidsfrist", "# öppna tidsfrister"

## 10.3 Now: the dashboard and the first steps
Status: done
Depends on: 10.2
Suggested model: opus high

- A header with the date and the primary action "Add a document", which uploads from the
  dashboard (the Documents upload, reused); beside it the ways into What if and Drafts.
- One "Needs your attention" list: findings, documents waiting for review, drafts needing
  action. Stat tiles for the expected monthly total and the open deadlines with the next one's
  countdown; coming up as a short strip of the timeline; the benefits; the latest documents.
- A new file: a guided start of three steps with their progress (answer the questions, add a
  first document, check what was read), each step's state derived from the existing views;
  sections without content stay away until there is some. A half-started file (answers but no
  document) shows the remaining steps above the dashboard.
- Every amount and date as the views serve them, with their origin; nothing new is computed.

Files: `frontend/src/app/(app)/now/`, `frontend/src/components/objects/`,
`frontend/src/app/(app)/documents/upload.tsx`, `frontend/src/messages/*/now.json`.

Done when:
- [x] The screen rule holds for Now with Aleksi's file, with an empty file and with a
  half-started one
- [x] A document uploaded from Now appears in the attention list while it is read and after
  (Playwright, replayed intake)
- [x] The guided start's three states are covered by component tests on fixtures
- [x] The demo story's steps on Now pass unchanged in what they do

Notes:
- Done 2026-11-11 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off the new texts below as written (2026-11-11).
  Plan approved by the owner with
  the recommended choices: one upload control on Now, in the header (step 2 of the guided start
  points to it, so there is one file input on the page); failed documents in the attention list
  only while they offer an action; the header's links "Try a change" and "Write a letter";
  screenshots taken by `e2e/now.spec.ts` when `RAINDEER_SCREENSHOTS=1` is set. The job offers
  card the owner raised in this session is parked in `STATUS.md` as its own phase after phase 10.
- What it is: `now/now.tsx` (header with the date, "Add a document" and the two links; the
  guided start; the tiles; Coming up; the attention list beside benefits, latest documents and
  reminders), `now/guided-start.tsx`, `now/attention-list.tsx`, `now/section.tsx`. Now reads
  `GET /v1/now`, `GET /v1/documents` and `GET /v1/me` under `["now"]`, `["documents"]` and
  `["me"]` (shared with the shell, Documents and the deal screen) and no longer `GET /v1/file`.
  No API request changed shape and no model request is involved.
- The guided start's steps come from the views: the questions are done when
  `me.onboarding.missing_required` is empty (as the sign-in callback decides), a document when
  `GET /v1/documents` has one, the check when one is `reviewed`. The first open step is "Next".
  Step 3 links the newest `extracted` document, says when one is being read, and says when every
  document failed (from the review: otherwise a file with only an unsupported receipt had no way
  on). While a step is open, every section without content stays away, the attention list too;
  once all three are done the start goes and the list shows "Nothing needs your attention".
- The attention list: the view's findings in its order (a document waiting for review is its
  `document_review` finding), then documents being read, read without their finding in the
  view yet, or failed with an action, then drafts needing action (their own section is gone; the
  header links to Drafts). Now polls `["documents"]` as Documents does while one is being read
  and fetches `["now"]` again when the set being read changes, so the review finding replaces
  the document's row without a reload.
- Tiles: `StatTile` for the expected total (with its origin) and the open deadlines with the
  next one's `DueDate` (the API's `days_remaining`, its origin). Each only when the view has one:
  a file with no tracked deadline no longer shows "0" (from the review, for the owner's look).
  Coming up is a strip of tiles (`TimelineEntryCard`'s new `tile` layout) with each entry's
  actions; latest documents are the view's three newest.
- `documents/upload.tsx`: `useUpload` with the Documents drop zone (unchanged) and an
  `UploadButton` for a header, its formats read out through `aria-describedby`.
- Evidence: `now/now.test.tsx` (15: the guided start empty, half-started, waiting for the check,
  being read, all failed and done; the list's makeup and order and no duplicate for a review
  finding; the tiles; tracking without a reload; the header; uploading from Now through reading
  to the review finding, with the poll; Finnish), the Documents upload tests unchanged and green.
  `e2e/now.spec.ts` (delete, sign in as new, the empty file, onboarding, the half-started file, the
  decision uploaded from Now's header shown "Waiting to be read" / "Being read" in the list and
  then as "Check what was read: Kela decision", its review, Aleksi's file; axe at 1280 and 360 px
  in both themes and no overflow at 360 px for each state). `aleksi.spec.ts` unchanged in what it
  does (`answerOnboarding`, `check` and `expectNoOverflow` moved to `e2e/support.ts`).
  `just lint test` green (backend 8177, frontend 451, then 452 after the review's fixes, with
  `just lint-frontend` again). `just e2e` 22 / 22 on the demo stack. Screenshots:
  `docs/tasks/screenshots/10.3-now-{empty,started,aleksi}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Fixed: the Notes; step 3 when every document
  failed; "Later" in English to match fi and sv; the upload's messages capped in width. Checked:
  the e2e order (the full run passes with `now.spec.ts` before shell, What if and Your file).
  Left: the finding card's comment names the prototype's "Findings to review" section, which is
  still that file's name for it.
- New texts for the owner's sign-off (`now.json`, and one in `documents.json`):
  - `actions.whatIf`: "Try a change" / "Kokeile muutosta" / "Pröva en ändring"
  - `actions.drafts`: "Write a letter" / "Kirjoita kirje" / "Skriv ett brev"
  - `start.title`: "Getting started" / "Näin pääset alkuun" / "Kom i gång"
  - `start.intro`: "Three steps, then this page shows what needs your attention." / "Kolme
    vaihetta, ja sen jälkeen näet täällä, mikä vaatii huomiotasi." / "Tre steg, sedan visar den
    här sidan vad som behöver din uppmärksamhet."
  - `start.progress`: "{done} of 3 done" / "{done} / 3 valmiina" / "{done} av 3 klara"
  - `start.status`: "Done", "Next", "Later" / "Valmis", "Seuraavaksi", "Myöhemmin" / "Klart",
    "Nästa", "Senare"
  - `start.questions`: "Tell us about your situation", "A few questions about your household,
    housing and income.", "Answer the questions" / "Kerro tilanteestasi", "Muutama kysymys
    kotitaloudestasi, asumisestasi ja tuloistasi.", "Vastaa kysymyksiin" / "Berätta om din
    situation", "Några frågor om ditt hushåll, ditt boende och dina inkomster.", "Svara på
    frågorna"
  - `start.document`: "Add your first document", "A decision, a payslip or your rental
    agreement. Use “Add a document” at the top of the page." / "Lisää ensimmäinen asiakirjasi",
    "Päätös, palkkalaskelma tai vuokrasopimus. Käytä sivun yläreunan painiketta ”Lisää
    asiakirja”." / "Lägg till ditt första dokument", "Ett beslut, en lönespecifikation eller ditt
    hyresavtal. Använd ”Lägg till ett dokument” högst upp på sidan."
  - `start.review`: "Check what was read", "Confirm or correct the values read from your
    document.", "Your document is being read. This takes a moment.", "Your document couldn't be
    read." (plural "Your documents couldn't be read.") + " Add a decision, a payslip or a rental
    agreement.", "Check the document" / "Tarkista, mitä luettiin", "Vahvista tai korjaa
    asiakirjastasi luetut tiedot.", "Asiakirjaasi luetaan. Tämä kestää hetken.", "Asiakirjaasi
    (Asiakirjojasi) ei voitu lukea. Lisää päätös, palkkalaskelma tai vuokrasopimus.", "Tarkista
    asiakirja" / "Kontrollera det som lästes", "Bekräfta eller rätta värdena som lästes från ditt
    dokument.", "Ditt dokument läses. Det tar en stund.", "Ditt dokument (Dina dokument) kunde
    inte läsas. Lägg till ett beslut, en lönespecifikation eller ett hyresavtal.", "Kontrollera
    dokumentet"
  - `attention`: "Needs your attention", "Nothing needs your attention right now.", "Open the
    document" / "Vaatii huomiotasi", "Mikään ei vaadi huomiotasi juuri nyt.", "Avaa asiakirja" /
    "Behöver din uppmärksamhet", "Inget behöver din uppmärksamhet just nu.", "Öppna dokumentet"
  - `documents`: "Latest documents", "All documents" / "Viimeisimmät asiakirjat", "Kaikki
    asiakirjat" / "Senaste dokument", "Alla dokument"
  - `documents.upload.formats` (the header upload's description): "PDF, JPEG or PNG, up to
    20 MB." / "PDF, JPEG tai PNG, enintään 20 Mt." / "PDF, JPEG eller PNG, högst 20 MB."
  - Removed with the old layout: `now.empty.*`, `now.drafts.*`, `now.findings.title`, `.new`
    and `.empty`, `now.comingUp.empty`.

## 10.14 Design refresh: typeface, surfaces, motion
Status: done
Depends on: 10.3, owner: review ADR-0032
Suggested model: opus high

Runs next, before 10.4 (added 2026-11-11; "The design refresh" above has why and the number).

- Type: the candidates of ADR-0032 on the component page with the app's own headings, amounts
  and dates in fi, sv and en; each checked first for ä, ö, å, the euro sign, tabular figures
  and its licence. The owner's pick becomes `--font-heading` (and `--font-sans` if the body
  moves); Newsreader, and a family no longer used, leave `layout.tsx`. The type scale as
  tokens (display, title, section, body, small, eyebrow); `PageTitle`, `PageHeader`, the
  card's title, `StatTile` and the section headings take it, and the heading sizes written in
  the screens today are replaced by it.
- Surfaces: the card's head (icon on a tinted square, eyebrow, title), the highlighted card,
  numbered step circles, the stat tile's display figure, chips and buttons in the new shape;
  the depth treatments of ADR-0032 as tokens, side by side for the owner's pick, each with
  its contrast cases in the token test.
- Motion: the slower step and the entrance easing as tokens; the utilities (enter, stagger,
  lift, reveal) with their reduced forms; page transitions, with React's `<ViewTransition>`
  after a trial on the installed Next.js (its guide is in `node_modules/next/dist/docs`), or
  CSS entrances if the trial fails; the logo's antler tips lighting in turn as a component
  for 10.9, 10.10 and 10.12. Every utility on the component page with a replay control.
- The screens, the shell and Now included, take the new typeface and the type scale through
  the tokens and must not break: no overflow, their stories green. Their look is their own
  task's; the shell's and Now's is 10.15's.
- ADR-0032 with its final values, accepted; a line under "Amendments" in ADR-0031 pointing to
  it.

Files: `frontend/src/app/layout.tsx`, `frontend/src/app/globals.css`,
`frontend/src/app/reduced-motion.css`, `frontend/src/components/ui/`,
`frontend/src/components/shell/`, `frontend/src/app/(app)/layout.tsx`,
`frontend/src/app/(app)/now/`, `frontend/src/app/styleguide/`,
`frontend/src/app/design-tokens.test.ts`, `frontend/e2e/`, `docs/adr/0031-*.md`,
`docs/adr/0032-*.md`, `docs/tasks/screenshots/`.

Done when:
- [x] The owner picked the typeface, the body's family, the depth treatments and the page
  transition on the component page and approved it (date in Notes); ADR-0032 carries the
  final values and is accepted
- [x] A test fails on a serif family in `frontend/src`, on a heading size outside the type
  scale and on a keyframe outside `globals.css` and `reduced-motion.css`
- [x] The token test covers the new pairs: a display figure in the brand hue on its grounds,
  and text over each gradient and translucent ground at its weakest point, in both themes
- [x] With reduced motion only opacity changes: the existing check extended to every new
  utility and to a page transition, with the control that finds motion without the preference
- [x] A component test: a stat tile and a countdown render the served value at once, with no
  intermediate number in the DOM
- [x] The component page's screenshots (10.1's names) are retaken
- [x] Every (app) screen has no overflow at 360 px in the new typeface, and `just e2e` passes
  without a story waiting on an animation's time
- [x] `just lint test` green

Notes:
- Planned 2026-11-11 (Fable 5.2), after the owner's look at 10.1 to 10.3. The deck's PPTX
  theme names Arial and the PDF embeds it; the logo's wordmark is Inter 500. The heading
  typeface is one token used through `font-heading` in 24 files. If the session's plan shows
  the task doesn't fit one session, the shell and Now part is split off as 10.15 before work
  starts (`docs/tasks/README.md`).
- Split 2026-11-11 (owner, with the session's plan): the shell and Now in the new look are
  task 10.15. Why: this part already stops twice for the owner (the picks, then the look at
  the page), the type scale touches the headings of every screen, and the shell and Now add
  20 screenshots and the Now story's three file states.
- Done 2026-11-12 on `phase-10/ui-redesign`. The owner approved the component page's
  screenshots (2026-11-12).
- Picks (owner, 2026-11-12, on the component page, each as recommended): Manrope for headings
  and display figures, Inter for the body, all three depth treatments, page transitions with
  React's `<ViewTransition>`. ADR-0032 accepted as to its direction 2026-11-11 (owner, after
  reading it) and with its final values 2026-11-12.
- The check of the candidates (Manrope, Space Grotesk, Inter, Public Sans): each has ä ö å Ä Ö Å,
  the euro sign, the minus sign and the no-break space; tabular figures as the `tnum` feature
  (default digits proportional); `next/font/google` serves each as a variable font; SIL OFL
  1.1 with no reserved font name, so the files may go in the Keycloak theme with the licence.
  Read from Google Fonts' files and licences, then measured in the served files by
  `e2e/foundations.spec.ts` for the two picked.
- What it is: the type scale (`type-*`, seven steps: the plan's six and `type-item` for a
  row's heading, approved with the plan, plus `type-display-fit` for a stat tile's figure),
  depth and motion tokens and utilities in `globals.css`, each keyframe's fade-only form in
  `reduced-motion.css`; `IconTile`, `StepCircle`, `CardHead`, `Card highlighted`, `StatTile`
  (display figure, `tone`, `icon`), pill buttons, chips with a ring, the popover on the
  translucent ground; `LogoMark animated`; `PageTransition` and `SharedElement` in
  `components/shell/page-transition.tsx`, used by `(app)/template.tsx`. Every screen's
  headings moved to the scale (about 40 places, no heading level changed). Newsreader and
  Public Sans left `layout.tsx`. The component page shows the typeface on Now's texts in fi,
  sv and en, the three depth treatments, every motion utility with a replay control, and a
  pair of pages under `/styleguide/transition` for the page transition and a shared element;
  `proxy.ts` lets pages under `/styleguide` through without sign-in (development only).
- No user-facing text is new or changed (the component page's own labels are English and not
  user-facing); no API or model request changed.
- From the review (reviewer agent): the glow's layers were painted in the other order than the
  test composited them (dark `--primary` 4.35 on the overlap): swapped so indigo is on top;
  the translucent grounds' fills missed the text colour (the user's chat bubble) and the
  hero's stops: added, and the opacities raised (float 84 / 95 %, bar 66 / 88 %); the
  question's legend in onboarding was title-sized next to the h1: `type-section`; the guard
  missed large sizes outside a heading tag and arbitrary sizes: it now fails on `text-xl` and
  up and on `fontSize` outside the stylesheets (the wordmark allowed by name); entrances fill
  `backwards`; no `saturate()` on the blur. Recorded, not changed: a template remounts only
  for its own segment, so the list-to-item transition is for 10.4 and 10.15; the document's
  title is missing for about 400 ms after a client navigation (ADR-0032, "Known limits").
- Evidence: `src/app/type-and-motion.test.ts` (24: the source files, and the cases it must
  catch and allow); `design-tokens.test.ts` (11: the figure on four grounds, the highlighted
  card, the hero's stops, both glows and their overlap, both translucent grounds over every
  fill, both themes); `ui.test.tsx` and `values.test.tsx` (`textsOver`: a tile's figure and a
  countdown hold one text through a second of fake time); `logo.test.tsx`,
  `page-transition.test.tsx`, `proxy.test.ts`. `e2e/foundations.spec.ts` (18: every utility
  and a page transition moving without the preference and only fading with it; the served
  Manrope and Inter files; axe at 1280 and 360 px in both themes and no overflow at 360 px).
  `e2e/overflow.spec.ts`: /now, /benefits, /timeline, /documents, /what-if, /drafts,
  /your-file, /settings, /onboarding, /documents/[id] and /decisions/[id] without overflow at
  360 px (a draft's page wasn't in the test user's file). `just e2e` 28 / 28 on the demo stack
  (`support.ts` waits for the page's title, never for a time). `just lint test` green
  (backend 8177 passed, 4 skipped; frontend 488, then 493 after the review's fixes, with the
  frontend checks again). One Vitest run after the fixes had one failure that three reruns
  didn't show; not identified. Screenshots:
  `docs/tasks/screenshots/10.1-styleguide-{desktop,mobile}-{light,dark}.png`.

## 10.15 The shell and Now in the new look
Status: done
Depends on: 10.14
Suggested model: opus high

Split from 10.14 before it started (2026-11-11). Runs after 10.14 and before 10.4.

- The side bar, rail, mobile bar and user menu in ADR-0032's look, with the depth treatments
  and the page transition the owner picked in 10.14.
- Now: the header band, tiles, attention list, guided start (a step completing is a brand
  moment) and Coming up; sections entering in order, a row leaving the attention list when it
  is handled. No figure counts up.
- Only the shared components, the type scale and the motion utilities of 10.14; a part that is
  missing is added to the shared components and the component page, not to the screen.

Files: `frontend/src/components/shell/`, `frontend/src/app/(app)/layout.tsx`,
`frontend/src/app/(app)/now/`, `frontend/src/components/ui/`, `frontend/src/app/styleguide/`,
`frontend/e2e/`, `docs/tasks/screenshots/`.

Done when:
- [x] The screen rule holds for the shell at 1280, 900 and 360 px and for Now with Aleksi's
  file, an empty file and a half-started one
- [x] Their screenshots (10.2's and 10.3's names) are retaken, and the owner looked at them
- [x] `just e2e` passes without a story waiting on an animation's time
- [x] `just lint test` green

Notes:
- The proof of the look on two real screens before the nine still to come are built in it.
- From 10.14: `(app)/template.tsx` animates between sections only; a template remounts only
  when its own child segment changes, so a list-to-item transition needs a template at the
  list's segment (ADR-0032, "Known limits").
- Done 2026-11-12 on `phase-10/ui-redesign`. The owner approved the screenshots (2026-11-12).
- Plan approved by the owner as proposed (2026-11-12), with both recommendations: the moments
  remembered by the browser, and the finished start shown once more.
- What it is. Shell (`app-shell.tsx`, `nav-link.tsx`, `user-menu.tsx`): the phone's top bar
  sticky on `surface-bar` (the logo only), the mobile bar on `surface-float`, the current
  entry's icon on the brand-subtle ground (a pill on a phone and in the rail, a rounded square
  in the side bar, beside the moving indicator), the account trigger with its icon on a tinted
  circle and a chevron, the "More" sheet's header sticky on `surface-bar`. Now: `PageHeader
  band` (the shell paints `glow-header` on `main` when a band is in it: on the header alone the
  glow ended at a hard edge), sections as cards with `CardHead` and an icon (`Section`), the
  tiles with icons and the expected total in `tone="brand"`, the page's sections entering with
  `motion-stagger`, the guided start as a card with the progress as its eyebrow, `StepCircle`
  and the next step highlighted.
- New shared parts (ADR-0032, "Added in task 10.15"): `motion-leave` and `LeavingList` (a
  handled row fades and closes up, inert and hidden meanwhile; the list's empty line shows only
  once it has gone; the focus moves to the section when the row that had it leaves), used by
  the attention list; `motion-pop` and `motion-grow` with `StepCircle moment`, the step
  moment, after an entrance's time so it doesn't play while its card arrives; each with its
  fade-only form and on the component page (with the account trigger in the shell's parts).
- The moments: `lib/start-record.ts` keeps `{open, done}` (step names) in `localStorage`;
  cleared by the menu's sign-out and by the account deletion's. A step shown done for the first
  time gets its moment; when all are done the start shows once more, finished, where this
  browser saw it open. Not keyed per user (`GET /v1/me` has no id): a session that ends without
  signing out leaves the record to the next user of the browser, who may see a moment or the
  finished start once; only step names are stored.
- No user-facing text is new or changed (the component page's labels are English and not
  user-facing); no API or model request changed. Not done: a shared element from Now's latest
  documents into a document (its template belongs to Documents, 10.4).
- Review (`reviewer`, Opus). Blocking, fixed: the sheet's sticky header covered its close button
  (`z-10` dropped; `shell.spec.ts` now closes the sheet by the button too). Fixed: the account
  deletion's sign-out clears the record; focus and the empty line when the last row leaves; the
  moment waits for the card's entrance; the record compared by step names; `startDisplay`
  tested directly; the Now test proves the row leaving. Left: `LEAVE_MS` (500 ms) is tied to
  `--motion-slower` by a comment, not a test.
- Evidence: `components/ui/leaving-list.test.tsx` (12), `lib/start-record.test.ts` (4),
  `now/now.test.tsx` (the moments, `startDisplay`, the row leaving), `app-shell.test.tsx` and
  `settings.test.tsx` (the record cleared on both sign-outs). `e2e/foundations.spec.ts`:
  `leave`, `pop` and `grow` moving without the preference and only fading with it, now sampled
  frame by frame (one full run missed the 400 ms leave with a single read); `now.spec.ts`: the
  finished start once, then gone after a reload; `shell.spec.ts`: the sheet's close button.
  `just e2e` 29 / 29 on the demo stack. `just lint test` green (backend 8177 passed, 4 skipped;
  frontend 510, then 517 after the review's fixes with the frontend checks again; the backend
  unchanged since). Screenshots: `docs/tasks/screenshots/10.2-{now,styleguide}-{desktop,mobile}-{light,dark}.png`,
  `10.3-now-{empty,started,aleksi}-{desktop,mobile}-{light,dark}.png`; the component page's
  `10.1-styleguide-*` retaken with them.

## 10.4 Documents: an overview in groups, and the types that aren't read
Status: done
Depends on: 10.2, 10.14
Suggested model: sonnet high

- Backend, tests first: `document_actions` doesn't offer `retry_document` for a document that
  failed with `unsupported_type`. The command itself is unchanged.
- The wording for such a document: stored, of a type rAIndeer doesn't read yet; a neutral
  chip, not a failure. "Couldn't be read" stays for the failures a retry can help.
- The list: what needs the user on top (ready for review, being read, failed), then groups by
  kind (decisions and letters, income, housing, expenses) in a grid of one to three columns;
  each card with the type's icon, a short date and a status chip; chips to filter by group,
  with counts; newest first.
- The upload as an action in the page header and a drop target over the whole page; the large
  drop box only while the list is empty.

Files: `backend/src/raindeer/queries/_view.py`, `backend/src/raindeer/queries/documents.py`,
`backend/tests/queries/`, `frontend/src/app/(app)/documents/`,
`frontend/src/messages/*/documents.json`.

Done when:
- [x] A query test: a document failed as `unsupported_type` has no actions; one failed as
  `models_unavailable` still offers the retry
- [x] The screen rule holds for the list with Aleksi's documents, an empty list and one
  document being read
- [x] Filtering and the groups are covered by component tests; a group without documents isn't
  shown
- [x] `documents.spec.ts` passes with its changes

Notes:
- From 10.14: the page transition doesn't run from the list to a document (the template sits
  at `(app)`); a shared element from a document's card into its page needs a template at
  `documents/` (ADR-0032, "Known limits"). Not done here.
- Done 2026-11-12 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-12).
- Plan approved by the owner as proposed (2026-11-12), with every recommendation: the texts as
  drafted, Now's getting-started line reworded, the unsupported document leaving Now's attention
  list, `PageHeader band` on Documents, `FilterChips` and `format.shortTimestamp` as shared
  additions; `not_recognized` keeps its retry.
- What it is. Backend: `document_actions(status, failure_reason)` offers no `retry_document` for
  `unsupported_type`; `retry_document` itself still accepts it (tested). Documents
  (`documents.tsx`, `document-groups.ts`): the header band with the upload; "Needs you" on top
  (being read, ready for review, failed with a retry) as rows in a card, a reviewed one leaving
  with `LeavingList` and the section closing after its last row, the focus moving to the first
  group; then the groups by kind (decisions and letters, income, housing, expenses, other for a
  failed unclassified one) as a grid of one to three cards by container width, each card one
  stretched link with the type's icon, a short date and a status chip; newest first; the filter
  (`FilterChips`, a radio group) with counts that include the top, shown from two kinds on, a
  kind with no documents left falling back to all; a document being read has no kind yet and
  shows under every filter. A stored type: the neutral chip "Stored, not read" and the line
  "rAIndeer doesn't read this type of document yet…", on the list, the detail page and Now's
  latest documents. Upload: one state for the header button, the empty list's box and a drop
  anywhere on the page (`usePageDrop`: files only, an overlay with `motion-enter`, none while a
  file is being sent); the large box only while the list is empty.
- Shared additions: `components/ui/filter-chips.tsx` (on the component page, with tests),
  `format.shortTimestamp` ("Oct 5, 2026"). `DocumentStatus` shows its state as a `StatusChip`
  (info while read, warning for the review, success when reviewed, danger for a failure, neutral
  when stored), so Now's attention rows show the chip too.
- Texts for sign-off, fi, sv and en (`documents.json`): `list.empty` (now the empty state's
  title), `list.needsYou`, `list.filter`, `list.all`, `list.kind.*`, `status.notRead`,
  `failure.unsupported_type` (reworded), `upload.drop`; `now.json`: `start.review.failed`
  (reworded, no count). fi and sv drafted by the agent.
- Outside the files list: `now/now.tsx` (latest documents' wording), `now/guided-start.tsx`
  (the count argument dropped), two unit tests made robust to load, both passing alone before:
  Benefits' "opens the three seeded benefits' traces" given 15 s (3.9 s of its 5 s at HEAD
  under the full suite, 5.5 s with this task's tests), the decision chat test waiting for the
  panel, which mounts after its own threads request.
- Review (`reviewer`, Opus): nothing blocking. Fixed: the "Needs you" section unmounted before
  its last row could leave (now it closes after, the focus moving to the first group); Now's
  latest documents still said "Couldn't be read" for a stored type; the filter's fallback
  untested (now tested, and the choice let go); the drop overlay shown while a file was being
  sent (now none, and a second drop sends nothing, tested); the overlay moved out of the
  stagger; an unused id; the groups' count badges decoration. Left: the story checks the list
  with reduced motion only (`foundations.spec.ts` covers the utilities moving).
- Evidence: `document-groups.test.ts` (16), `documents.test.tsx` (the groups, the filter and its
  fallback, a stored type on the list and the detail page, a row leaving and the section closing,
  the page drop, a drop while sending, the empty box), `ui.test.tsx` (`FilterChips`),
  `now.test.tsx` (a stored latest document); backend `test_queries_documents.py` and
  `test_queries_actions.py`. `documents.spec.ts`: the empty list, one document being read (the
  real response held at `parsing` during the checks, as the replayed reading can end first), the
  payslip dropped on the page and reviewed, then Aleksi's seeded file with the stored letter and
  receipt and the filter by keyboard; axe at 1280 and 360 px in both themes with reduced motion.
  `just e2e` 29 passed, 1 skipped (`shell.spec.ts`'s screenshot-only test) on the demo stack.
  `just lint test` green (backend 8179 passed, 4 skipped; frontend 548). Screenshots:
  `docs/tasks/screenshots/10.4-documents-{aleksi,reading,empty}-{desktop,mobile}-{light,dark}.png`.

## 10.5 Decision: the explanation, values and citations without the clutter
Status: done
Depends on: 10.2, 10.14
Suggested model: opus high

- `Claims`: a value in a sentence carries its origin on itself (ADR-0031: underline style and
  icon per origin, with a name for screen readers), not a pill after it; one legend line per
  card.
- Citations: each sentence keeps a small numbered mark; the sources are listed once at the
  card's foot, each still opening its sheet or drawer. Every claim keeps its citation
  (AGENTS.md rule 7).
- The headline once: the mode's first sentence isn't repeated when it says the same; the task
  checks the stored explanations for how often it does.
- A strip of the decision's key values on top (amount, period, the appeal deadline with its
  countdown), from `DecisionDetail`.
- "What the decision says": one note for the origin when every row has the same, a mark only
  on a row that differs.
- `Claims` is shared with the chat's answers and the drafted fields: both checked.

Files: `frontend/src/components/objects/claims.tsx`, `frontend/src/components/provenance/`,
`frontend/src/app/(app)/decisions/[id]/`, `frontend/src/messages/*/decision.json`,
`frontend/src/messages/*/provenance.json`.

Done when:
- [x] The screen rule holds for Aleksi's decision in each of the three modes
- [x] Component tests: every value slot has an origin name in the accessibility tree; every
  citation of a claim is reachable from its mark; a headline repeated in a mode shows once
- [x] The chat panel's answer and a drafted field render with the new `Claims` (their tests
  and the demo story's chat and draft steps)
- [x] No model request of the demo story changes

Notes:
- From 10.14: the explanation's headline (`explanation.tsx`, a sentence of claims) took
  `type-section`, weight 600, in the move to the type scale; a sentence may want the body's
  weight. This task decides. Decided (plan, owner 2026-11-12): `type-section` at weight 500,
  the values in it at 600; it reads as a sentence and needs no new step on the scale.
- Done 2026-11-12 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-12).
- Plan approved by the owner as proposed (2026-11-12), with every recommendation.
- The stored explanations, checked: 8 (the demo cassette, the six explain cassettes of the agent
  eval, the recorded API example). In 3 of them, plain language's first sentence is the headline
  word for word (the demo's, Aleksi 2026-08 and 2026-09), and in the recorded example too; easy
  language and legal detail never repeat it. So only an exact repeat goes: the same words around
  the same values (spaces, case and the closing stop ignored); its citations move to the
  headline (`claim-sources.ts`, `withoutRepeatedLead`).
- What it is. `Claims` (`claims.tsx`, `claim-sources.ts`, `provenance/origin.tsx`): a value is
  underlined by its origin (document solid, calculated double, estimate wavy, told by you dotted,
  unknown dashed) with an icon, named for screen readers ("€412.00 (From a document)"); a value
  whose slot names its object (`decision.*`, `deadline.*` with `ref`, ADR-0024) opens that
  object's origin, as a `span role=button` so a period still wraps. After each sentence the
  numbers of its sources; at the foot the sources once, numbered as the marks, each opening its
  sheet or drawer, and one legend line of the origins used. A mark opens what its entry opens; a
  catalog entry, which opens nothing, is linked from its mark. An optional `lead` sentence (the
  headline). The decision: a strip of the amount, the period (`format.shortPeriod`) and the
  appeal deadline's days left (the API's `days_remaining`, the status's word once done or
  missed); "What the decision says" with one origin note and a badge only on a row that
  differs; the cards with heads and icons (`decisions/[id]/section.tsx`; `CardHead` gained
  `titleRef`); the mode switch on the shared `SegmentedControl` (a radio group now), the text
  entering on a change; the page's sections in order (`motion-stagger`), the header band.
  Drafts: the card numbers its drafted fields' sources once and shows one foot (`shared`,
  `ClaimsFoot`). Chat answers: their own foot, per answer. The component page shows the
  origins, marks, sources and legend (`/styleguide#claims`).
- Found in the screenshots: Chrome breaks a line at the end of a span that wraps even inside a
  `nowrap` one, so a mark after a period's icon fell to a line of its own. A period now wraps
  only up to its last word, which stays with the icon and the marks (tested).
- Texts for sign-off, fi, sv and en: `provenance.json`: `inText` ("({origin})"), `legend`
  ("Where the values come from"), `sources` ("Sources"), `sourceMark` ("Source {number}:
  {source}", a mark's name); `decision.json`: `fields.originAll` ("Where these values come
  from:"), `fields.originRest` ("Where the unmarked values come from:"), `keyValues.daysLeft`
  ("{days} days left"), `keyValues.today` ("Today"), `keyValues.by` ("By {date}"). fi and sv
  drafted by the agent.
- Outside the files list: `components/ui/card.tsx` (`titleRef`), `components/objects/format.ts`
  (`shortPeriod`), `drafts/[id]/fields.tsx` (one foot for the card), the styleguide, the tests of
  chat, drafts and Claims, `e2e/aleksi.spec.ts`.
- Left as is: the marks are about 11.5 px wide, enough for WCAG 2.1 AA (2.5.8 is 2.2) but small
  on a phone: worth the owner's eye on the mobile screenshots. A field being edited keeps its
  sources in the card's list while its claims are hidden. Radix's trigger puts `type="button"`
  on the value's span (harmless). The decision's own "Legal sources" card (the letter's legal
  basis from intake) is unchanged but for its head.
- Review (`reviewer`, Opus): nothing blocking. Fixed: the notes (texts, the headline's weight,
  the check of the stored explanations); one sources list for the drafts card, not one per field
  (tested with two fields citing the same decision); the drafts legend using the same check as
  the claimed fields; "Passed" only from the API's `missed`, a deadline past its day otherwise
  "2 days ago" (`objects.due.ago`); a comment on which appeal deadline the tile takes.
- Found by `just e2e`: the component page's demo with a period broke hydration (Node and
  Chrome format a date range with different spaces), and React rebuilt the page under
  `foundations.spec.ts`. The demo shows a date for that origin instead. The app's screens load
  their values on the client, so they don't meet this; a period rendered on the server would.
- Evidence: `claim-sources.test.ts` (15: numbering, the repeat, origins), `claims.test.tsx` (24:
  every origin named, a value opening its object by mouse and keyboard, every citation from its
  mark, sources once, the legend, the lead, marks held to their last word), `decision.test.tsx`
  (the strip, its deadline states, the origin note, the headline once on the recorded
  explanation, the modes as a radio group), `draft.test.tsx` (one foot for two fields citing the
  decision), `chat-panel.test.tsx` (the answer's value, mark, sources and legend).
  `aleksi.spec.ts`: the decision in each mode at 1280 and 360 px, light and dark, reduced
  motion, axe and no overflow, the headline once; its chat and draft steps unchanged and
  passing. The demo stack logged no cassette miss and no error: no model request changed (the
  diff touches no request). `just e2e` 29 passed, 1 skipped (`shell.spec.ts`'s
  screenshot-only test). `just lint test` green (backend 8179 passed, 4 skipped; frontend 584).
  Screenshots: `docs/tasks/screenshots/10.5-decision-{plain,easy,legal}-{desktop,mobile}-{light,dark}.png`.

## 10.6 Your file: categories side by side, series as one row
Status: done
Depends on: 10.2, 10.14
Suggested model: sonnet high

- A header that says what the file holds: values by origin, and what is still to confirm.
- A card per category in two columns (one below 1024 px); a value per row with its label, its
  origin mark and an edit control named after the value; proposed values on top with their
  confirm and dismiss.
- A value recorded month by month (earned income) is one row showing the current month, with
  the months in a small table behind it, each correctable.
- The correction stays in place, with the focus handling it has.

Files: `frontend/src/app/(app)/your-file/`, `frontend/src/messages/*/file.json`.

Done when:
- [x] The screen rule holds for Aleksi's file and an empty one
- [x] Component tests: a monthly series renders as one row with its months; correcting a month
  moves the focus as before
- [x] `your-file.spec.ts` passes with its changes

Notes:
- Done 2026-11-12 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-12).
- Plan approved by the owner (2026-11-12) with option A: the API marks a key recorded month by
  month. `FactItem.periodic` (`queries/_items.py`, from the registry's `periodic`, ADR-0016) is
  new in the view; `openapi.json` and the client regenerated. No API request changed. The
  frontend fixtures that build a `FactItem` carry it, and so do the recorded examples
  `docs/api/examples/document-*.json`. The agents aren't shown it: `list_facts` and
  `get_document` leave it out (`agents/tools.py`, `_FACTS_NOT_SHOWN`), so no model request
  changes. Found by `just test`: the field reached the chat agent's tool results and the
  replayed chat turns missed their cassettes; with it left out they replay again.
- What it is. Header band, then two stat tiles: "Values in your file" (every value and every
  month, the count by origin in each origin's underline and icon: the page's one legend) and "To
  check" (highlighted while above 0). A card per category with `CardHead` and an icon, in a
  grid of two columns from 1024 px (`lg`, where the side bar is full width), one below. A row: the label, the value underlined by its origin as a button opening
  "Where this comes from" (named "€780.00 a month (From a document). Show where this comes
  from"), the edit control named after the value ("Correct Rent"); a value to check carries the
  "To check" chip and a bar with Confirm, Dismiss and Correct, and its row comes first in its
  card. A dismissed row leaves (`LeavingList`), the focus going to the card's title.
- A series (`file-rows.ts`): a periodic key's facts, from two months on, are one row, keyed by
  the key so a corrected month keeps it (one month is a value with its period: a table of one
  repeated it, found in the screenshots); it shows the newest month's value (its confirmed one, else the one to check)
  and names the month. "Show the months (n)" (`aria-expanded`, `motion-reveal`) opens a table:
  month (row header, the chip on a month to check), value with its origin, and Correct, or
  Confirm, Dismiss and Correct. Open by itself while a month waits. A month's correction opens
  in its row ("Correct value for Earned income, gross, August 2026"); after it, the new month's
  Correct button takes the focus, as a single value's does, once: the page then forgets it, so a
  table closed and opened again leaves the focus on its toggle; a dismissed month gives the focus
  to the toggle. "Current month" is the newest on record: the frontend has no clock (the demo's is
  the backend's).
- Texts for sign-off, fi, sv and en (`file.json`): `empty.title`, `empty.description` (the old
  `empty` split for `EmptyState`), `summary.values`, `summary.origin`, `summary.waiting`,
  `summary.nothing`, `toCheck` (replaces `proposed`, "Waiting for you to check it"),
  `correctLabel`, `months.show`, `months.hide`, `months.caption`, `months.month`, `months.value`,
  `months.of`. fi and sv drafted by the agent.
- Outside the files list: the backend view and its test, `agents/tools.py`, `openapi.json`,
  `docs/api/examples/document-*.json`, `schema.d.ts`, the fixtures in `documents.test.tsx`, `questionnaire.test.tsx`, `what-if/fixtures.ts`,
  `what-if/inputs.test.ts`.
- For the owner's eye: the two-column grid lines cards up by row, so a short card (Household)
  leaves space under it beside a long one (Housing). Two independent columns would close it but
  read down each column first; left as a row grid, which keeps the category order for every
  reader. "Values in your file" counts every month of a series (16 for Aleksi, 13 rows).
- Left as is: dismissing the last value of a category removes its card, title included, so the
  focus falls to the page; the old screen did the same for its section. After Confirm the row
  moves out of the values to check and the focus falls to the page, as before.
- Review (`reviewer`, Opus): nothing blocking. Fixed: a reopened months table took the focus
  after a correction (the focus is now taken once; the test failed without the fix); tests for a
  dismissed month's focus and for a value to check's Confirm and Dismiss with its card's title
  taking the focus after a dismiss; the to-check state checked in the browser (the story uploads
  a payslip into an empty file: axe in both themes and widths, screenshots); `monthOf`'s dead
  fallback; a comment. A table of one month dropped (above).
- Evidence: backend `test_queries_file.py` (`periodic` on a monthly key and not on rent),
  `test_agents_chat_cassettes.py` (the chat turns replay: no model request changed),
  `test_queries_agents_examples.py` (the examples with the field). `file-rows.test.ts` (11:
  series, the shown month, the order, a single month as a value, the stable key, the counts),
  `your-file.test.tsx` (11: the header's counts and legend, the cards in order, every value's
  origin name and edit control, a series as one row with its table by keyboard, a month to check
  opening it, a value corrected and a month corrected with the focus after, the focus taken once,
  a dismissed month and a dismissed value, the invalid value, the empty file, axe).
  `your-file.spec.ts`: values to check (a payslip uploaded into an empty file), Aleksi's seeded
  file with its months opened by keyboard and a month's correction cancelled, and the empty file,
  each at 1280 and 360 px in both themes with reduced motion, axe and no overflow. `just e2e` 30
  passed, 1 skipped (`shell.spec.ts`'s screenshot-only test), before the review's fixes; after
  them `your-file.spec.ts` and `aleksi.spec.ts` passed again. `just lint test` green (backend
  8180 passed, 4 skipped; frontend 602). Screenshots:
  `docs/tasks/screenshots/10.6-your-file-{aleksi,to-check,empty}-{desktop,mobile}-{light,dark}.png`.

## 10.7 Timeline API: decisions and received documents as past events
Status: done
Depends on: —
Suggested model: sonnet high

- `GET /v1/timeline` gains `events`, sorted by date: a decision (its decision date as stored,
  with its origin, benefit and authority) and a received document (the date it was received,
  in Europe/Helsinki, its type and status). `entries` is unchanged, so Now's "coming up" is.
- No new date is computed and none comes from a model: the decision's date is the reviewed
  value on the decision, the document's is `received_at`.
- A query only: no command, no migration. `backend/openapi.json` regenerated, the frontend
  client with it.

Files: `backend/src/raindeer/queries/timeline.py`, `backend/src/raindeer/queries/_items.py`,
`backend/tests/queries/`, `backend/openapi.json`, `frontend/src/lib/api/schema.d.ts`,
`docs/api/examples/` if the timeline has an example there.

Done when:
- [x] Query tests, written first: the events of a seeded persona in order; a decision without
  a date and a dismissed document are left out or handled as the test names; another user's
  events never appear
- [x] `just openapi` and `pnpm gen:api` leave no diff; `just lint test` green
- [x] The frontend builds and the existing timeline tests pass without reading `events`

Notes:
- Done 2026-11-12, plan approved as proposed. `events` holds `DecisionEvent` (`decision_date` as
  `Sourced[date]`, so a corrected date is the user's; authority, benefit, status, document) and
  `DocumentEvent` (`received_on`, the Helsinki date of `received_at`, without provenance: it is
  when the app stored the file; type, status, failure reason), by date, then a decision before a
  document, then id.
- Documents have no dismissed status, so the criterion reads as: proposed decisions (their date
  not reviewed; a proposed one may have none) and dismissed ones are left out, superseded ones
  kept, and every document is listed in any status, a failed one too (tested).
- The chat's `list_deadlines` tool leaves `events` out, as 10.6 left out `periodic`: every
  recorded agent request stays the same (a test checks the result's keys).
- `timeline-tracked.json` re-recorded for its `events` (owner's choice: that file only). The
  seed has made Aleksi's found deadline an appeal since 2026-11-03 (a0768f2), so the example's
  deadline and the timeline test's heading changed with it; `decision-seeded.json` and the Now
  examples still show the reconsideration request (parked in `STATUS.md`).
- Aleksi has two housing allowance decisions on 2026-09-15 (the letter's two rows), so 10.8
  shows two decision events that look alike.

## 10.8 Timeline: an axis with today on it
Status: done
Depends on: 10.2, 10.7, 10.14
Suggested model: opus high

- A time axis: months as marks, today as a line, the past above it (decisions, documents,
  finished deadlines) and what is coming below, each entry on the rail at its date. In the
  markup it is an ordered list.
- From 1024 px a strip above it: the months across, a dot per entry in its lane (your
  deadlines, obligations, replies you wait for, decisions and documents), today marked; a dot
  leads to its entry. Chips filter by lane.
- An entry shows how close it is in calm words and a tone, its status, its actions (track,
  dismiss, complete) and its link, as today.
- Now's "coming up" uses the same row.

Files: `frontend/src/app/(app)/timeline/`, `frontend/src/components/objects/entry-cards.tsx`,
`frontend/src/messages/*/timeline.json`.

Done when:
- [x] The screen rule holds for Aleksi's timeline and an empty one (axe at 1280 and 360 px in
  both themes with reduced motion, no overflow on a phone; the owner approved the screenshots
  and signed off the texts, 2026-11-13)
- [x] Component tests: entries and events in date order around today; the lane filter; the
  strip's dots match the list
- [x] Tracking and dismissing a deadline from the timeline pass in the demo story (in the seeded
  story `e2e/timeline.spec.ts`, owner's choice; see Notes)

Notes:
- Plan approved as proposed (2026-11-13), with the recommended answers: tracking and dismissing
  in a new seeded story `e2e/timeline.spec.ts` (`just seed aleksi` leaves his appeal proposed),
  since the Aleksi story tracks it from the chat before the timeline; the past shows its latest
  5 entries and a "Show N earlier entries" button; five lanes with the chips at every width and
  the strip from 1024 px; Now's "Coming up" as the same row instead of tiles.
- The axis is one ordered list of month marks, rows and today's row (`aria-current="date"`), so a
  row alone in its month leaves (`LeavingList`, which gained `as="li"`) with its mark, the focus
  going to today; a filter reset (its lane emptied) also puts the focus on today. Items are
  merged on the API's dates (`timeline-items.ts`): an event before an entry on the same day; a
  deadline done before its due date stays at its due date. The strip's positions are layout
  only; every date shown and the closeness words are the API's (`days_remaining`).
- Tone: a deadline or obligation within 7 days a warning, a passed open deadline danger, done
  success, missed danger, a reply's date info (neutral once passed). A finished deadline's
  status is its chip.
- Also changed outside the timeline: the decision page's deadline row (the same shared row: the
  closeness chip, and the due date without "· in N days") and Now's "Coming up" (screenshots
  `10.8-now-aleksi-*`). `aleksi.spec.ts`'s timeline step now takes the appeal row's link: the
  letter's two rows put two decision events, each with its own link, above it.
- Aleksi's two housing allowance decisions of 2026-09-15 give two strip dots with the same name
  and different targets (known from 10.7).
- `just e2e` was run with a config reusing the dev server another session had on port 3100;
  `sign-in.spec.ts` then can't read `next.log` (it exists only when Playwright starts Next), its
  other steps passed. Every other story passed.
- New and changed texts (`timeline.json`, fi / sv / en), signed off by the owner as written
  (2026-11-13), with the screenshots (the 10.5 decision screenshots re-saved with the new
  deadline row included):
  - `intro`: What has happened in your case and what's coming, by date. / Mitä asiassasi on
    tapahtunut ja mitä on tulossa, päivämäärän mukaan. / Vad som har hänt i ditt ärende och vad
    som kommer, efter datum.
  - `empty.title`: Nothing on your timeline yet / Aikajanallasi ei ole vielä mitään / Inget på
    din tidslinje ännu
  - `empty.description`: Your documents, your decisions and the deadlines they set show here,
    each on its date. / Asiakirjasi, päätöksesi ja niiden määräajat näkyvät täällä, kukin omana
    päivänään. / Dina dokument, dina beslut och tidsfristerna i dem visas här, vart och ett på
    sitt datum.
  - `todayMark`: Today / Tänään / I dag
  - `list`: Your timeline / Aikajanasi / Din tidslinje
  - `strip`: The months at a glance / Kuukaudet yhdellä silmäyksellä / Månaderna i överblick
  - `dot`: {lane}: {title}, {date} (all three)
  - `filter`: Show on the timeline / Näytä aikajanalla / Visa på tidslinjen
  - `all`: All / Kaikki / Alla
  - `lane`: Your deadlines, Obligations, Replies you wait for, Decisions, Documents /
    Määräaikasi, Velvollisuudet, Odottamasi vastaukset, Päätökset, Asiakirjat / Dina
    tidsfrister, Skyldigheter, Svar du väntar på, Beslut, Dokument
  - `earlier`: Show # earlier entry / entries / Näytä # aiempi merkintä / aiempaa merkintää /
    Visa # tidigare post / poster
  - `decisionStatus`: In force, Replaced by a newer decision / Voimassa, Korvattu uudemmalla
    päätöksellä / I kraft, Ersatt av ett nyare beslut
  - `received`: Received {date} / Vastaanotettu {date} / Mottaget {date}
  - `openDocument`: Open the document / Avaa asiakirja / Öppna dokumentet (as elsewhere)
  - Reused: the decision's title ("Decision on {benefit}"), the document types and statuses,
    the authorities, "Open the decision", the due words.
- Reviewer: nothing blocking. Fixed from it: the focus lost when a lone row's month left or the
  filter reset (the flat axis, two tests), a `slice` bound, the focus ring on an entry reached
  from a dot, `DueDate`'s prop named `showWhen`.

## 10.9 Landing page
Status: done
Depends on: 10.1, 10.14, owner: accept ADR-0030
Suggested model: opus high

- `/` as a public page (ADR-0030): what rAIndeer does, the deal, how it starts, the language
  switch, "Sign in". A valid session goes on to `/now`. The proxy's matcher lets `/` through
  and nothing else.
- Pictures of the product as the open decision above settles it; if with values, cards from
  the app's components on the TEST persona's fixture values, marked "Example".
- The page is where the refresh shows most (ADR-0032): the hero on the brand gradient with
  the logo's antler tips lighting in turn, sections revealed on scroll as an enhancement (the
  content is there at once without support and with reduced motion), the example cards
  entering in order.
- Texts in a new `landing.json` in fi, sv and en; page metadata.
- The service worker doesn't serve a stale `/` across a sign-in or sign-out.
- The Playwright stories start on `/`.

Files: `frontend/src/app/page.tsx`, `frontend/src/app/(landing)/` or beside `page.tsx`,
`frontend/src/proxy.ts`, `frontend/src/messages/*/landing.json`,
`frontend/src/messages/*/index.ts`, `frontend/serwist.config.mjs`, `frontend/e2e/`.

Done when:
- [x] Signed out, `/` renders the landing page and `/now` still redirects to sign-in with
  `returnTo`; signed in, `/` redirects to `/now` (proxy tests and the sign-in story)
- [x] The screen rule holds for the landing page; it makes no API request (axe at 1280 and 360
  px in both themes with reduced motion, no overflow on a phone; the owner approved the
  screenshots and signed off the texts, 2026-11-13)
- [x] Sign-out ends on the landing page
- [x] No amount or date on the page comes from anywhere but the fixtures, and each pictured
  card is marked as an example (a component test)

Notes:
- Plan approved as proposed (2026-11-13), with the recommended answers: ADR-0030 accepted as
  written (its two mentions of "task 10.9" for the Keycloak theme corrected to 10.10); the
  pictures as cards with the TEST persona's values, marked "Example". "Create an account" comes
  with 10.10.
- The examples are Aleksi's housing allowance decision (`(landing)/example.ts`): the amounts,
  periods and decision date of `evals/golden/extraction/aleksi-housing-allowance-revised.json`
  and the deadline engine's golden case for it (due 2026-10-23, served 2026-09-23,
  `backend/tests/engines/deadlines/cases/golden.yaml`); `example.test.ts` holds them to both
  files. The cards are inert (no link, no button), each value with its origin on it and a
  legend; no closeness chip ("in N days" needs a clock).
- Proxy: `/` passes signed out and redirects a signed-in visit to `/now`; the matcher is
  unchanged. Sign-out and account deletion already returned to the app's origin
  (`post_logout_redirect_uri`); only the stories changed (`sign-in`, `your-file`, `aleksi`).
- Service worker: `serwist.config.mjs` unchanged. It is network-only and precaches nothing of
  the routes but `/offline`, and `/` renders per request (`no-cache`; the production build adds
  `no-store`). `pwa.spec.ts` gained a check of `/` across a sign-out and a sign-in; it passed on a
  production build (2026-11-13, after the owner's sign-off).
- The language switch writes the locale cookie and re-renders (`router.refresh()`), no request;
  `SegmentedControl` gained an optional `lang` per segment, so each language is named in itself.
- Motion: the hero's text enters, the logo's tips light, the example cards stagger; the
  sections below take a new utility, `motion-scroll` (globals.css, on the component page):
  scroll-driven `rise`, only with no motion preference and where `animation-timeline: view()`
  is supported, so otherwise there is no animation at all. The landing story runs axe with
  reduced motion, as the component page's does: mid-scroll a section is half-faded.
- Stories: `signInTo` and the Aleksi story start on `/` and its "Sign in"; sign-in from there
  lands on Now, then the story goes to its page. The re-sign-ins after deleting an account in
  `documents`, `now` and `timeline` keep the deep link, which covers the `returnTo` path.
- `just e2e` was run with a config reusing the dev server another session had on port 3100
  (as in 10.8): `sign-in.spec.ts` then can't read `next.log`, its other steps passed; every
  other story passed (the Aleksi story on the replaying demo worker). After the sign-off, with
  port 3100 free, `pwa.spec.ts` (production build) and `sign-in.spec.ts` (its own dev server,
  `next.log` included) passed.
- Reviewer: nothing blocking in the code. Fixed from it: the fi and sv cards named the remedy
  "oikaisuvaatimus" / "begäran om omprövning" where a housing allowance decision has a
  "valitus" / "besvär" (as `provenance.json` names its rule); "Esittely-ympäristö"; the month
  lines' grammar in fi and sv; wording nits in fi and sv; a comment in `pwa.spec.ts`.
- New texts (`landing.json`, all new; en / fi / sv), signed off by the owner as written
  (2026-11-13), with the screenshots:
  - `meta.title`: rAIndeer – Know what you're entitled to / rAIndeer – Tiedä, mihin sinulla on oikeus / rAIndeer – Vet vad du har rätt till
  - `meta.description`: A personal case file for your benefit decisions, payslips and official letters: it explains them, keeps track of your deadlines and prepares drafts that you send yourself. / Henkilökohtainen kansio etuuspäätöksillesi, palkkalaskelmillesi ja viranomaisten kirjeille: se selittää ne, pitää kirjaa määräajoistasi ja valmistelee luonnoksia, jotka lähetät itse. / En personlig mapp för dina förmånsbeslut, lönespecifikationer och brev från myndigheter: den förklarar dem, håller reda på dina tidsfrister och förbereder utkast som du skickar själv.
  - `signIn`: Sign in / Kirjaudu sisään / Logga in
  - `language`: Language / Kieli / Språk
  - `hero.eyebrow`: Your personal case file / Henkilökohtainen kansiosi / Din personliga mapp
  - `hero.title`: Know what you're entitled to. / Tiedä, mihin sinulla on oikeus. / Vet vad du har rätt till.
  - `hero.lead`: rAIndeer keeps your benefit decisions, payslips and official letters in one place. It explains what they say, keeps track of your deadlines and prepares drafts that you send yourself. / rAIndeer kokoaa etuuspäätöksesi, palkkalaskelmasi ja viranomaisten kirjeet yhteen paikkaan. Se selittää, mitä niissä sanotaan, pitää kirjaa määräajoistasi ja valmistelee luonnoksia, jotka lähetät itse. / rAIndeer samlar dina förmånsbeslut, lönespecifikationer och brev från myndigheter på ett ställe. Den förklarar vad de säger, håller reda på dina tidsfrister och förbereder utkast som du skickar själv.
  - `hero.how`: How it starts / Näin pääset alkuun / Kom i gång
  - `example.title`: An example case file / Esimerkkikansio / En exempelmapp
  - `example.note`: Made-up values from a test case file. / Keksittyjä arvoja testikansiosta. / Påhittade värden från en testmapp.
  - `example.badge`: Example / Esimerkki / Exempel
  - `example.decision.eyebrow`: Kela · decision of {date} / Kela · päätös {date} / FPA · beslut {date}
  - `example.decision.title`: Housing allowance / Asumistuki / Bostadsbidrag
  - `example.decision.from`: From {date} / Alkaen {date} / Från {date}
  - `example.decision.before`: Before, in {month}: / Aiemmin ({month}): / Tidigare, i {month}:
  - `example.deadline.eyebrow`: Deadline / Määräaika / Tidsfrist
  - `example.deadline.title`: Appeal against the decision / Valitus päätöksestä / Besvär över beslutet
  - `example.deadline.due`: Due by / Viimeistään / Senast
  - `example.deadline.basis`: Counted by the rules: received on {served}, then {days, plural, one {# day} other {# days}}. / Laskettu sääntöjen mukaan: tiedoksisaanti {served}, sen jälkeen {days, plural, one {# päivä} other {# päivää}}. / Beräknad enligt reglerna: delgiven {served}, därefter {days, plural, one {# dag} other {# dagar}}.
  - `example.draft.eyebrow`: Draft / Luonnos / Utkast
  - `example.draft.title`: Appeal to Kela / Valitus Kelan päätöksestä / Besvär till FPA
  - `example.draft.body`: Written for you to read, change and send yourself. / Kirjoitettu sinulle luettavaksi ja muokattavaksi. Lähetät sen itse. / Skrivet för dig att läsa och ändra. Du skickar det själv.
  - `features.title`: What it does / Mitä se tekee / Vad den gör
  - `features.reads.title`: Reads your documents / Lukee asiakirjasi / Läser dina dokument
  - `features.reads.body`: Upload a decision, a payslip or a letter. It reads the values and shows where each one came from. / Lisää päätös, palkkalaskelma tai kirje. Se lukee arvot ja näyttää, mistä kukin arvo on peräisin. / Lägg till ett beslut, en lönespecifikation eller ett brev. Den läser värdena och visar var vart och ett kommer ifrån.
  - `features.explains.title`: Explains decisions / Selittää päätökset / Förklarar beslut
  - `features.explains.body`: What was decided and why, in plain words, with the law and the authority's guidance cited. / Mitä päätettiin ja miksi, selkeästi sanottuna, lakiin ja viranomaisen ohjeisiin viitaten. / Vad som beslutades och varför, i klartext, med hänvisning till lagen och myndighetens anvisningar.
  - `features.deadlines.title`: Keeps your deadlines / Pitää kirjaa määräajoista / Håller reda på tidsfrister
  - `features.deadlines.body`: Appeal and reporting deadlines are counted by the rules, not guessed, with a reminder before they pass. / Muutoksenhaun ja ilmoitusten määräajat lasketaan sääntöjen mukaan eikä arvata, ja saat muistutuksen ennen kuin ne umpeutuvat. / Tidsfrister för besvär och anmälningar beräknas enligt reglerna, inte genom gissningar, med en påminnelse innan de går ut.
  - `features.whatIf.title`: Simulates changes / Kokeilee muutoksia / Simulerar ändringar
  - `features.whatIf.body`: If your income or rent changes, see what it would mean for your benefits before it happens. / Jos tulosi tai vuokrasi muuttuvat, näet etukäteen, mitä se tarkoittaisi etuuksillesi. / Om din inkomst eller hyra ändras ser du i förväg vad det skulle betyda för dina förmåner.
  - `features.drafts.title`: Prepares drafts / Valmistelee luonnoksia / Förbereder utkast
  - `features.drafts.body`: Replies, appeals and notices of change, drafted for you to check and send. / Vastaukset, valitukset ja muutosilmoitukset luonnoksina, jotka tarkistat ja lähetät itse. / Svar, besvär och ändringsanmälningar som utkast som du kontrollerar och skickar själv.
  - `deal.title`: The deal / Näin palvelu toimii / Så fungerar tjänsten
  - `deal.lead`: rAIndeer explains and prepares. You decide and act. / rAIndeer selittää ja valmistelee. Sinä päätät ja toimit. / rAIndeer förklarar och förbereder. Du bestämmer och agerar.
  - `start.title`: How it starts / Näin pääset alkuun / Kom i gång
  - `start.signIn.title`: Sign in / Kirjaudu sisään / Logga in
  - `start.signIn.body`: Choose your language and whether you want plain language. / Valitse kieli ja se, haluatko selkeää kieltä. / Välj språk och om du vill ha klarspråk.
  - `start.questions.title`: Answer a few questions / Vastaa muutamaan kysymykseen / Svara på några frågor
  - `start.questions.body`: About your household, your housing and the benefits you receive. You can skip any of them. / Kotitaloudestasi, asumisestasi ja saamistasi etuuksista. Voit ohittaa minkä tahansa niistä. / Om ditt hushåll, ditt boende och de förmåner du får. Du kan hoppa över vilken som helst av dem.
  - `start.documents.title`: Bring your documents / Tuo asiakirjasi / Ta med dina dokument
  - `start.documents.body`: Upload a decision or a payslip and see what it says and what follows from it. / Lisää päätös tai palkkalaskelma ja näe, mitä siinä sanotaan ja mitä siitä seuraa. / Lägg till ett beslut eller en lönespecifikation och se vad det säger och vad som följer av det.
  - `footer.demo`: A demonstration environment: use made-up details only, never your own. / Esittely-ympäristö: käytä vain keksittyjä tietoja, älä koskaan omiasi. / En demonstrationsmiljö: använd bara påhittade uppgifter, aldrig dina egna.
  - Reused: the deal's three lines (`auth.welcome.deal`), the languages' names
    (`auth.welcome.languages`), the origin names and the legend (`provenance`).

## 10.10 Sign-in and sign-up in the brand design
Status: done
Depends on: 10.1, 10.9, owner: accept ADR-0030; owner present (the realm is recreated)
Suggested model: opus high

- First, the theme mechanics of the pinned Keycloak version from its documentation: the parent
  theme, what a `login` theme may override, how messages and locales work, and how a client
  asks for the registration page and a language.
- The `raindeer` login theme in `infra/keycloak/themes/`: the tokens of ADR-0031 for both
  colour schemes, the mark, the typefaces from the theme's own resources (the ones picked in
  10.14, ADR-0032; their files bundled, nothing fetched), the hero ground and the card's
  entrance in plain CSS with their reduced-motion form, the texts in fi, sv and en, the
  notice on the registration page. Mounted in Compose.
- The realm file: `loginTheme`, `displayName` "rAIndeer", registration on with the email as
  the username, the three locales.
- The app: "Create an account" on the landing page; `/auth/login` passes the app's language
  on, and with `register=1` starts on the registration page.
- Playwright: the sign-in story on the themed page, a sign-up story with a new address per run.

Files: `infra/keycloak/themes/raindeer/login/`, `infra/keycloak/realm-raindeer.json`,
`infra/compose/docker-compose.yml`, `frontend/src/app/auth/login/route.ts`,
`frontend/src/lib/session/oidc.ts`, `frontend/e2e/`, `docs/owner-checklist.md`,
the backend's realm tests.

Done when:
- [x] The sign-in, registration, logout confirmation and error pages show the theme in fi, sv
  and en, in both colour schemes, at 1280 and 360 px (screenshots); axe reports no serious
  violation on them (`keycloak-theme.spec.ts`, 2026-11-13; the owner approved the screenshots
  and signed off the texts, 2026-11-13)
- [x] The Keycloak pages request nothing from another origin (the browser's network log)
- [x] The sign-up story passes: landing page, create an account, the deal screen
- [x] The sign-in story and the realm tests pass on the recreated realm
- [x] The owner checklist has the steps to recreate the realm, and the owner has run them
  (2026-11-13)

Notes:
- Plan approved as proposed (2026-11-13), with the recommended answers: the email address as the
  username; the two OFL texts downloaded from `github.com/google/fonts` (`ofl/manrope/`,
  `ofl/inter/`); the realm's default locale Finnish, as the app's.
- Keycloak 26.7.4's mechanics, read from the image's own theme jar and the server admin guide:
  `keycloak.v2` (PatternFly 5, `parent=base`, `darkMode=true`, which follows
  `prefers-color-scheme`) is the parent; a child theme inherits its templates, resources and
  properties and overrides by file and by message key; `base` holds the logout confirmation,
  error and info pages and the fi and sv messages. A client asks for the registration page with
  `prompt=create` and for a language with `ui_locales` (after the user's own choice and profile,
  before the cookie and Accept-Language).
- The theme (`infra/keycloak/themes/raindeer/login/`): `keycloak.v2`'s stylesheet, then
  `css/raindeer.css`: the app's tokens copied from `globals.css` (`keycloak-theme.test.ts` keeps
  them equal), mapped onto PatternFly's variables; the hero gradient as the page ground in both
  schemes; the mark (`img/mark.svg`, the logo's paths, white strokes on the hero ground) and the
  wordmark as live text, the "AI" in the hero's lavender; Manrope and Inter as the latin woff2
  files `next/font` already serves, with their licences; pill buttons, 44 px fields with a
  3:1 border and a focus ring; underlined links in text. The card rises in (400 ms), with
  reduced motion only fades. No template is replaced wholesale; two are copies with one change
  each, to redo on an upgrade: `register.ftl` (the demo notice) and `logout-confirm.ftl` (its
  button's `tabindex="4"` removed, a serious axe violation).
- Realm: `loginTheme`, `displayName` "rAIndeer", `internationalizationEnabled` with fi, sv, en
  (default fi), `registrationAllowed`, `registrationEmailAsUsername`, `verifyEmail: false`;
  password reset stays off. The imported test users keep their usernames (`aino.testi`), so
  `just token aino.testi` and `just seed --user aino.testi` work; they sign in by email address.
  Compose mounts the theme read-only.
- App: `/auth/login` passes the app's language (the locale cookie, else Accept-Language, as the
  pages pick it) as `ui_locales`, and `register=1` adds `prompt=create`. The landing page has
  "Create an account" in the hero (beside "Sign in", now a ghost button there) and with "Sign in"
  at the end of "How it starts"; the header keeps "Sign in".
- Stories: `signIn` fills "Email" with `aino.testi@example.com`; Keycloak's logout button is now
  "Sign out" (`confirmSignOut`, in any of the three languages). New: `keycloak-theme.spec.ts`
  (the four pages in en, fi and sv, both schemes, 1280 and 360 px: the h1, the language, the
  wordmark, axe, no overflow, no subresource from another origin; the entrance and its reduced
  form) and `sign-up.spec.ts` (landing page, "Create an account", a new `signup-<uuid>@example.com`
  per run, the deal screen, onboarding). The sign-up accounts stay in the local realm until it is
  recreated.
- Before the realm was recreated, the theme was built and checked on a throwaway Keycloak
  container (port 8081, in-memory, dummy secrets), removed afterwards.
- New texts (en / fi / sv), signed off by the owner as written (2026-11-13), with the
  screenshots:
  - `landing.createAccount`: Create an account / Luo tili / Skapa ett konto
  - Theme `loginTitle` (the page title): the realm's name, "rAIndeer", in all three
  - `loginAccountTitle`, `doLogIn`: Sign in / Kirjaudu sisään / Logga in
  - `noAccount`: No account yet? / Eikö sinulla ole vielä tiliä? / Har du inget konto än?
  - `registerTitle`: Create an account / Luo tili / Skapa ett konto
  - `doRegister`: Create account / Luo tili / Skapa konto
  - `backToLogin`: Back to sign-in / Takaisin kirjautumiseen / Tillbaka till inloggningen
  - `raindeerDemoNotice`: This is a demonstration environment. Use made-up details only, never
    your own name or email address. / Tämä on esittely-ympäristö. Käytä vain keksittyjä tietoja,
    älä koskaan omaa nimeäsi tai sähköpostiosoitettasi. / Det här är en demonstrationsmiljö.
    Använd bara påhittade uppgifter, aldrig ditt eget namn eller din egen e-postadress.
  - `logoutConfirmTitle`, `doLogout`: Sign out / Kirjaudu ulos / Logga ut
  - `logoutConfirmHeader`: Do you want to sign out? / Haluatko kirjautua ulos? / Vill du logga ut?
  - `errorTitle`: Something went wrong / Jokin meni vikaan / Något gick fel
  - `backToApplication`: Back to rAIndeer / Takaisin rAIndeeriin / Tillbaka till rAIndeer
  - Keycloak's own texts stay for the rest (field labels, "Required fields", its error
    messages).
- Checks (2026-11-13, on the recreated realm): `just lint test` green (8197 backend, 646
  frontend tests); the realm tests and the live Keycloak notifier tests, 19 passed, none skipped.
  Playwright on `just demo-up`: every story, 41 passed and the shell's screenshot-only test
  skipped; the Aleksi story then passed with its fix (it confirmed Keycloak's logout by the old
  "Logout"; now `confirmSignOut`), every model answer replayed; `pwa.spec.ts` passed on a
  production build. Against a plain `just api` without the worker, the stories that wait for a
  document's reading or use the demo clock fail; that is the stack, not this task. The
  network check counts subresources; the navigation passes through the app's login route by
  design. Screenshots: `10.10-<page>[-fi|-sv]-<desktop|mobile>-<light|dark>.png` for `sign-in`,
  `register`, `logout` and `error` (every combination in English, the desktop light in fi and
  sv), and `10.10-landing-*` for the landing page's new action.
- The owner's look (2026-11-13): the fields' outline faded out along the bottom edge while the
  eye button beside them had one all round. PatternFly draws a field's bottom edge apart, in
  `::after`, which the theme had made transparent; now `::before` carries all four sides and
  `::after` none, and hover (primary), focus (ring) and an error (danger) recolour that one
  outline. Screenshots retaken; `keycloak-theme.spec.ts` and `sign-up.spec.ts` passed again.
- Reviewer: nothing blocking. Fixed from it: the card's and the header's entrance take ADR-0032's
  entrance easing with `backwards` fill, as `motion-enter` (`--ease-enter` copied and under the
  equality test); unused copied tokens dropped, and the mark's two written-out colours named in a
  comment. Its username question was settled on the recreated realm (`just token aino.testi`).

## 10.11 Benefits, What if and Drafts in the new design

Split (owner, 2026-11-13, with the plan): four screens, the trace they share and up to 32
screenshots don't fit one session. 10.11a takes Benefits and What if with the trace; 10.11b
the Drafts list and the draft's page. What both share stays as written here:

- The screens on the shared components: page header, cards, stat tiles, status chips,
  skeletons, the number utility in their tables.
- Each reorganised where it is a plain list today (the saved scenarios, the drafts list); the
  calculation trace and the month tables keep their content.
- No change to what is computed or sent.

## 10.11a Benefits and What if in the new design
Status: done
Depends on: 10.2, 10.14
Suggested model: sonnet high

- Benefits: a card per benefit with its status as a chip and its monthly amount as the lead
  figure (the view's value, never summed); the reproduction with a chip saying whether ours
  matches the decision; the empty state on `EmptyState`.
- What if: the type picker as cards; the saved scenarios as a grid of cards instead of a list;
  the result's headline as a stat tile, its blocks with card heads; the saved scenario's view
  and the form on the shared card. The month tables and the bars keep their content and don't
  animate.
- The trace opens with the reveal motion; its content is unchanged.

Files: `frontend/src/app/(app)/benefits/`, `frontend/src/app/(app)/what-if/`,
`frontend/src/components/trace/`, `frontend/src/messages/*/{benefits,whatIf}.json`,
`frontend/e2e/what-if.spec.ts`.

Done when:
- [x] The screen rule holds for Benefits and What if with Aleksi's file and with an empty one
- [x] `what-if.spec.ts` and the demo story's Benefits and What if steps pass with their changes

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-13).
- What it is. Benefits: header band, the sections entering in order; a card per benefit with
  `CardHead` (an icon per benefit, `benefit-icon.ts`) and its status as a chip (paid success,
  changed info, maybe eligible warning, ended and not relevant neutral); the monthly amount and
  the period as stat tiles (the view's values as they are; one column below 640 px, the full
  period kept so no shown value changes); the latest decision as a row; "Still needed" with a
  warning icon; the reproduction with a chip (Matches success, Differs warning, Not recomputed
  neutral) on the same branches as its sentence; the empty state on `EmptyState`. What if: header
  band; the type picker as cards with an icon per type (`type-icon.ts`), the picked one
  highlighted, "Coming" as a neutral chip; the saved scenarios as a grid of cards (type, status
  chip, when calculated, the total); the form and the saved view on `Card` with `CardHead` (the
  saved view's heading still takes the focus, through `titleRef`); the result's headline as a
  highlighted stat tile, each benefit, the wages and the total a card of its own with the single
  provenance in the head, "What changes" with its kinds as chips (calculated info, your action
  warning, good to know neutral). The month tables and the bars keep their content and don't
  animate. The trace opens with `motion-reveal`, its chevron on the motion token.
- One visible change in a value's form: the saved card shows its total signed ("+€2,680.29"), as
  the result's headline does; it was unsigned. The value is the response's (`useSigned` formats
  it with `signDisplay: "exceptZero"`).
- Texts for sign-off, fi, sv and en (fi and sv drafted by the agent):
  - `benefits.empty.title` (the old `empty` split for `EmptyState`): "No benefits to show yet" /
    "Näytettäviä etuuksia ei vielä ole" / "Det finns inga förmåner att visa ännu";
    `benefits.empty.description`: the rest of the old sentence, unchanged.
  - `benefits.reproduction.chip.matches`: "Matches" / "Täsmää" / "Stämmer";
    `chip.differs`: "Differs" / "Eroaa" / "Skiljer sig"; `chip.none`: "Not recomputed" /
    "Ei laskettu uudelleen" / "Inte omräknat".
  - `whatIf.saved.totalLabel` (replaces `saved.total`, which carried the amount in the
    sentence): "Change in wages and benefits, before tax" / "Palkan ja etuuksien muutos ennen
    veroja" / "Förändring i lön och förmåner, före skatt".
- Evidence: `benefits.test.tsx` (the status chips' tone and word, the stat tiles' label and
  value, the reproduction's chip in its three cases, the empty state's heading), `what-if.test.tsx`
  (the headline tile highlighted with its label and the signed total, the what-changes chips, the
  "Coming" chip, the saved scenarios as cards in a list with the status chip and the signed total;
  the per-type tests find the form by its name, now that its heading heads the card),
  `trace.test.tsx` (the panel the button controls unfolds with `motion-reveal`). `just lint
  test` green (backend 8197 passed, 4 skipped; Vitest 646). `what-if.spec.ts`: a new test with an empty file
  (Benefits' empty state, What if with nothing saved), and the story's result, saved list,
  confirmed scenario and Aleksi's Benefits with a trace open, each at 1280 and 360 px in both
  themes with reduced motion, axe and no overflow; the headline tile not tabular, the month table
  tabular. `what-if.spec.ts` (2) and `aleksi.spec.ts` passed on `just demo-up`. Screenshots:
  `docs/tasks/screenshots/10.11a-benefits-{aleksi,empty}-{desktop,mobile}-{light,dark}.png`,
  `10.11a-what-if-{empty,result,saved,confirmed}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Done: these Notes; a comment on the two buttons
  that carry `Card`'s classes (a button can't be the div). Left: `text-[15px]` on "Still needed"
  was there before (not a heading size); the saved card's accessible name no longer has the old
  " · " and ": " separators between its parts (spans, so word breaks remain; the spec's
  `/^I take a job.*Saved/` matches).

## 10.11b Drafts and the draft's page in the new design
Status: done
Depends on: 10.11a
Suggested model: sonnet high

- The Drafts list: the status groups stay regions with a count; a draft is a card that is one
  link (type, status chip, letter language, updated, reply due); the new draft on a card with a
  head; the empty state on `EmptyState`.
- The draft's page: header band; the status steps as a stepper (`StepCircle`, `aria-current`
  kept, a status chip); fields, letter, status and export on `Card` with `CardHead`. The focus
  handling and the confirm and discard flows unchanged. `components/objects/section.tsx` stays
  for Settings (10.12).

Files: `frontend/src/app/(app)/drafts/`, `frontend/src/messages/*/drafts.json`,
`frontend/e2e/drafts.spec.ts` (new).

Done when:
- [x] The screen rule holds for the Drafts list and the draft's page with Aleksi's file and with
  an empty one
- [x] The demo story's draft steps pass with their changes

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-13), "Nyt" and "Nu" included.
- What it is. The Drafts list: header band, the sections entering in order; each status group a
  region named by its status with an icon and the count beside the heading (decoration, as
  Documents'); each draft a `Card interactive` in a list whose type is one link stretched over the
  card, with an icon per type (`draft-icon.ts`), its status as a chip (owner, with the plan: Draft
  neutral, Ready to submit info, Submitted success, Waiting for a reply info, Answered success), the
  letter's language and when it changed on one line, and the reply expected with its origin's
  button raised above the link; "Start a draft" on `Card` with `CardHead`; the empty state on
  `EmptyState`. The draft's page: header band; Details, Letter, Status and Download each a region on
  `Card` with `CardHead` (`[id]/draft-card.tsx`; the Letter's heading still takes the focus after
  "Write the text", through `titleRef`); the status steps as a stepper with `StepCircle` (done before
  the current step, next on it, later after), `aria-current="step"` kept, the state in words as a
  chip on the done steps ("Done") and the current one ("Current"), none on the later ones (owner,
  with the plan); the current status as a chip in the Status card's head. The focus handling, the
  confirm and the discard flows unchanged; `components/objects/section.tsx` unchanged (Settings).
- One fix found by the new spec: a field's choice (`select`) is as wide as its longest option and
  went past the card at 360 px (a data request's recipient); now capped at the card's width.
- Texts for sign-off, fi, sv and en (fi and sv drafted by the agent):
  - `drafts.empty.title` (the old `empty` split for `EmptyState`): "No drafts yet" / "Luonnoksia ei
    vielä ole" / "Inga utkast ännu"; `drafts.empty.description`: the rest of the old sentence,
    unchanged.
  - `drafts.status.step.done`: "Done" / "Tehty" / "Klart"; `drafts.status.step.current`:
    "Current" / "Nyt" / "Nu". ("Tehty", not "Valmis" as on Now, beside the step "Valmis
    lähetettäväksi". "Nyt" and "Nu" say "now", shorter than "Nykyinen" / "Aktuell"; kept by the
    owner.)
- Evidence: `drafts.test.tsx` (each draft a card in a list with one link, the chips' word and tone,
  the count, the reply's origin a button of its own, the empty state's heading beside "Start a
  draft", the letter's language and update on one line), `draft.test.tsx` (the stepper's circle
  states, `aria-current`, the chips on done and current steps, the head's chip, every card a region
  with its heading; the status helper reads the step's label). `just lint test` green (backend 8197
  passed, 4 skipped; Vitest 648). `drafts.spec.ts` (new): an empty file through `delete_account`
  (the empty list, then a data request started from its card) and Aleksi's seeded file (an appeal
  started through the API as the decision's "Draft request" starts it, marked ready and submitted
  through the confirmation; a data request, the one type the reply table gives a period, submitted
  too and another left at its first step; the list by status, the reply's origin opening over the
  list above the card's link, the whole card opening the draft), each screen at 1280 and 360 px in both themes with reduced motion, axe and no overflow.
  `aleksi.spec.ts`: its `checkDecision` generalised to `checkScreen`, which also checks the draft
  with its written letter. `drafts.spec.ts` (2) and `aleksi.spec.ts` passed on `just demo-up`.
  Screenshots: `docs/tasks/screenshots/10.11b-drafts-{empty,aleksi}-{desktop,mobile}-{light,dark}.png`,
  `10.11b-draft-{new,submitted,letter}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Done: the reply's origin on a list card checked in
  the browser (above); the list's card renamed `DraftItem` (the page's helper is `DraftCard`); the
  count's `aria-hidden` asserted; a comment corrected; "Nyt" / "Nu" kept by the owner (above).

## 10.12 The remaining screens: welcome, onboarding, settings, document, chat

Split (owner, 2026-11-13, with the plan): about ten screens and dialogs and some 40 screenshots
don't fit one session. 10.12a takes the first screens after sign-up, Settings and the two
standalone pages; 10.12b the document's page, the review form, the chat panel and the two sheets.
What both share stays as written here:

- The deal screen and the onboarding questions as the first screens after sign-up: the mark,
  progress, one clear action per step.
- Settings with the theme and the language; the document's page and the review form; the chat
  panel; the provenance drawer and the section sheet; the sign-in error and the offline page.

## 10.12a Welcome, onboarding, Settings, the sign-in error and the offline page
Status: done
Depends on: 10.2, 10.14
Suggested model: sonnet high

- The deal screen: the mark and wordmark, the deal as rows with icons, the preferences on a card;
  the setup's three steps (preferences, questions, what to bring) with `StepCircle` on the deal
  screen, the questions and the checklist (owner, with the plan).
- Onboarding stays in the app shell (owner, with the plan): the question on a card with a
  progress bar beside "Question N of M"; the checklist as cards with an icon per type, the upload
  as the one primary action.
- Settings: header band; Appearance (the theme switch), Language and reading, Account, each on
  `Card` with `CardHead`.
- The sign-in error and the offline page: the mark, the content on a card, the retry on the
  shared button.

Files: `frontend/src/app/welcome/`, `frontend/src/app/(app)/onboarding/`,
`frontend/src/app/(app)/settings/`, `frontend/src/app/auth/error/`, `frontend/src/app/offline/`,
`frontend/src/components/ui/`, `frontend/src/messages/*/{auth,onboarding,settings}.json`,
`frontend/e2e/{settings,sign-up,pwa}.spec.ts`.

Done when:
- [x] The screen rule holds for each of these screens
- [x] The theme chosen in Settings holds across a reload and a sign-out
- [x] The demo story's onboarding steps pass with their changes

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-13).
- What it is. The setup's three steps (`onboarding/setup-steps.tsx`): an ordered list named
  "Getting started", a `StepCircle` per step, the current one `aria-current="step"`, a done one
  "(done)" for a screen reader; below 640 px only the current step's name is shown. The deal
  screen (`welcome/welcome.tsx`): the mark (its tips light once, the first load after sign-up)
  and the wordmark on the header glow, step 1, the title, the deal on a card as rows with an icon,
  the preferences on a card named by the step; the languages as cards, the chosen one highlighted
  (Settings has the same form). Onboarding, in the shell: step 2, a header band with "Question N
  of M" and a bar repeating it for the eye (`aria-hidden`, not animated), each question on a card
  that enters as the one before it goes; the checklist: step 3, a card per type with its icon
  (`TYPE_ICON` of Documents), the upload the one action. Settings: header band; Appearance (the
  user menu's theme switch; below 640 px without its icons, as "Järjestelmä" doesn't fit a
  phone's card beside them), Language and reading, Your account, each a region on `Card` with
  `CardHead`. The sign-in error and the offline page: the logo on the header glow, the content on
  a card, the error's retry on the shared button. `components/objects/section.tsx` removed (its
  last user was Settings). The theme already held across a sign-out (the logout route deletes the
  session cookie only); now tested.
- Texts for sign-off, fi, sv and en (fi and sv drafted by the agent):
  - `onboarding.setup.label`: "Getting started" / "Aloitus" / "Kom i gång"
  - `onboarding.setup.preferences`: "Language and reading" / "Kieli ja luettavuus" / "Språk och
    läsbarhet"; `settings.reading.title`: the same in each language
  - `onboarding.setup.questions`: "A few questions" / "Muutama kysymys" / "Några frågor"
  - `onboarding.setup.documents`: "Your documents" / "Asiakirjasi" / "Dina dokument"
  - `onboarding.setup.done` (read after a done step's name, in brackets): "done" / "tehty" /
    "klart"
  - Settings' Appearance card takes the signed-off `shell.theme.label`.
- Evidence: `setup-steps.test.tsx` (the names, `aria-current`, the done step in words, the circles'
  states, fi), `welcome.test.tsx` (the wordmark, step 1 current, the deal as a named list, the
  preferences region, one button), `questionnaire.test.tsx` (step 2, the question on a card, the
  bar's share; the checklist's step 3, a card and icon per type, the one link, axe),
  `settings.test.tsx` (three region cards, the theme chosen in Appearance sets `data-theme` and the
  cookie), `error.test.tsx` (new: the wordmark, the title on a card, the retry a button link to
  `/auth/login`), `offline.test.tsx` (the mark once, each language on a card), `route.test.ts`
  (sign-out sets only the session cookie). `just lint test` green (backend 8197 passed, 4 skipped;
  Vitest 655). Playwright, each screen at 1280 and 360 px in both
  themes with reduced motion, axe and no overflow (`checkScreen`, now shared in `support.ts`):
  `sign-up.spec.ts` (the deal screen, a question, the checklist), `settings.spec.ts` (new: Settings,
  then Dark chosen, kept after a reload and on the landing page after a sign-out), `pages.spec.ts`
  (new: the sign-in error and the offline page). `pages`, `settings`, `sign-up` and `aleksi.spec.ts`
  passed on `just demo-up`. Screenshots:
  `docs/tasks/screenshots/10.12a-{welcome,onboarding-question,onboarding-checklist,settings,sign-in-error,offline}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): blocking only Prettier on `sign-up.spec.ts` (done). Done: a comment on
  the question card corrected (it enters; nothing leaves). Kept as they are with the owner's approval: the email reminders
  sit under "Language and reading" (the form is shared with the deal screen); the Appearance card
  and its switch are both named "Appearance" (read twice, axe passes). Left: the checklist's list
  is named by an `aria-label` with the title's text, as `PageHeader` gives its title no id; the
  shared `checkScreen` beside the specs' own copies, for 10.13's pass.

## 10.12b The document's page, the review form, chat and the sheets
Status: done
Depends on: 10.12a, 10.5
Suggested model: sonnet high

- The document's page and the review form on the shared cards; the chat panel (the side panel
  and the phone's sheet); the provenance drawer and the section sheet.

Files: `frontend/src/app/(app)/documents/[id]/`, `frontend/src/components/review/`,
`frontend/src/components/chat/`, `frontend/src/components/provenance/`.

Done when:
- [x] The screen rule holds for each of these screens and dialogs
- [x] The demo story's review, chat and provenance steps pass with their changes

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the text below as written (2026-11-13). Plan approved as proposed (the shared `SegmentedControl` for
  the review's choices, the shared `Sheet` left as it is).
- What it is. The document's page (`documents/[id]/document-detail.tsx`): header band with the type
  and the received time; a "This document" card (the type's icon, the status chip, the delay or
  failure line, the retry, the download with an icon), first in the reading order so a phone shows
  the state before the review, and in the right column from `lg` (so from `lg` the focus order runs
  right, then left); after review "Values read" and "Decisions" as cards with rows split by lines,
  each decision's name a link with a chevron; "Nothing was read" on `EmptyState`; "Review saved."
  with a check icon, still focused. The review form: each part (values read, values not found,
  decisions) a region card with a level-3 `CardHead`; the answers as `SegmentedControl` with icons,
  a radio group named by the value's legend (new `labelledBy` prop) at 44 px (new `size="lg"`, the
  touch target the old radios had); the legal basis on a tinted ground. Chat: the side panel on the
  card surface with a head; the question in a brand-subtle bubble; the question and "Ask" as one bar;
  messages enter with `motion-enter`; the phone's button a floating pill on the blurred surface; the
  object cards on `Card` with an icon per object type (`provenance/object-icon.ts`). The provenance
  drawer: an icon in its head, the chain as steps joined by a line, each with its object's icon. The
  section sheet: the statute's name above the title (in the law's language), the section's text on a
  tinted ground, the version's flags as status chips, Finlex as an outline button.
- Fixed on the way (both already wrong before this task): the phone's chat sheet grew past the top
  of the screen with a long thread (the sheet's `data-[side=bottom]:h-auto` beat the chat's height),
  hiding its title and close button; the provenance drawer and the section sheet were three
  quarters wide on a phone and `max-w-sm` on a desktop (the same cause). Now set by side.
- Outside the Files list: `components/ui/segmented-control.tsx` (`labelledBy`, `size`) and its test;
  `components/objects/claims.test.tsx` (the flag is a chip now, not appended to the validity line).
  The 10.5 decision screenshots changed with the chat panel and are saved again.
- Text for sign-off, fi, sv and en (fi and sv drafted by the agent):
  - `documents.detail.document`: "This document" / "Tämä asiakirja" / "Det här dokumentet"
- Evidence: `documents.test.tsx` (the header band; the regions in order, each a card; the decision
  link; the empty state; the card's name in fi and sv), `review-form.test.tsx` (each part a region
  card with an h3; the radio group named by the legend, 44 px, the arrow keys; the existing flows
  with the choices as radios), `ui.test.tsx` (`labelledBy`), `chat-panel.test.tsx` (the card and its
  head, the bar, the object card's icon and origin), `provenance-drawer.test.tsx` (a step per object
  with its icon, the head's icon), `section-version-sheet.test.tsx` (new: the statute above the title
  in Finnish, the text's ground, the flags as chips, axe). `just lint test` green (backend 8197
  passed, 4 skipped; Vitest 664). Playwright on `just demo-up`: `aleksi.spec.ts` (each screen at 1280
  and 360 px in both themes with reduced motion, axe and no overflow: the document's review, the
  reviewed document, the section sheet, the chat, the phone's chat sheet, the provenance drawer) and
  `documents.spec.ts` passed. Screenshots:
  `docs/tasks/screenshots/10.12b-{document-review,document-reviewed,chat,section,provenance}-{desktop,mobile}-{light,dark}.png`
  and `10.12b-chat-sheet-mobile-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Done: the decision's name lost its capital as a flex
  link (now on a span inside it); the review's answers back to 44 px. Kept as it is with the owner's
  approval: the statute's name in the section sheet in the tracked capitals of `type-eyebrow`. Left: the
  chat's aside repeats `Card`'s classes (an `aside` can't be `Card`'s `div`); the `ResizeObserver`
  stub sits in the review form's test, the one suite that renders the radio group inside a form.

## 10.16 The original in the app: a PDF or image shown beside its document
Status: done
Depends on: 10.12b
Suggested model: sonnet high

Added 2026-11-13 by the owner after 10.12b, run next, before 10.13; numbered 10.16 so no reference
to 10.13 changes. A small product feature in a phase that otherwise adds none (the owner's call):
the original is shown in the app instead of only offered as a download. No new dependency: the
browser's own PDF viewer; PDF.js was considered and left out (a new dependency and an ADR for a
small gain on phones).

- The file route (`GET /v1/documents/{id}/file`, `api/queries.py`) takes an optional
  `disposition=inline` and then answers `Content-Disposition: inline`; without it the answer stays
  `attachment`, so the download is unchanged. `backend/openapi.json` and the client regenerated.
- The document's page: from `lg` two equal columns, the right one the "This document" card and a
  new "The original" card, sticky while the review scrolls. A PDF in a frame titled with the card's
  name, the browser's viewer; a JPEG or PNG as an image.
- Below `lg`, or where the browser has no PDF viewer (`navigator.pdfViewerEnabled` false, as on
  Android Chrome), the card offers "Open the original" (the inline file in a new tab) in place of the
  frame; images are still shown.
- New texts, fi, sv and en: "The original" / "Alkuperäinen" / "Originalet"; "Open the original" /
  "Avaa alkuperäinen" / "Öppna originalet" (fi and sv drafted, for the owner's sign-off).

Files: `backend/src/raindeer/api/queries.py`, its route test, `backend/openapi.json`,
`frontend/src/lib/api/schema.d.ts`, `frontend/src/app/(app)/documents/[id]/`,
`frontend/src/messages/*/documents.json`, `frontend/e2e/aleksi.spec.ts`.

Done when:
- [x] A backend test: `disposition=inline` answers `inline`, no parameter answers `attachment`, both
  with `no-store` and `nosniff`; another user's document is still refused
- [x] Vitest: the frame for a PDF with its title, the image for a JPEG or PNG, "Open the original"
  when the browser has no PDF viewer, axe clean
- [x] The Aleksi story sees the decision's PDF frame load the inline file on the review, and the
  screen rule holds for the document's page (screenshots `10.16-document-*`)
- [x] `just lint test` green; `backend/openapi.json` and the generated client in step

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots and signed off
  the texts below as written (2026-11-13). Plan approved as proposed (the original's card after "This
  document" in one column, so a phone shows both before the review).
- What it is. `GET /v1/documents/{id}/file?disposition=inline` answers `inline; filename=...`;
  any other value is a 422; without it the download is unchanged. The document's page: from `lg`
  two equal columns, the right one sticky (`lg:top-10`, as the chat panel) with "This document" and
  "The original" (a document icon, neutral). A PDF in a frame titled "The original" when the screen
  is `lg` wide and `navigator.pdfViewerEnabled` is true (both read with `useSyncExternalStore`,
  false on the server); otherwise "Open the original" (outline button, external-link icon, a new
  tab with `noopener noreferrer`). A JPEG or PNG as an image, alt "The original", everywhere; from
  `lg` capped at the frame's height. The frame's height is `min(40rem, 100dvh - 24rem)`, at least
  18rem, so the sticky column fits the viewport (24rem: its top, the document's card and the head).
  No `sandbox` on the frame: it would stop Chrome's viewer.
- Outside the Files list: `frontend/vitest.setup.ts` (a default `matchMedia` that matches nothing:
  jsdom has none, and `review-form.test.tsx` renders the document's page too);
  `frontend/src/test-utils.tsx` (`violations` takes axe's options: `iframes: false` where the frame
  shows the browser's viewer, which axe in jsdom can't enter).
- The story runs on the full Chromium (`channel: "chromium"`, in `aleksi.spec.ts` only): Playwright's
  headless shell has no PDF viewer (`pdfViewerEnabled` false), so the page would show the link. Its
  window is 1280 x 8000: a screenshot taller than the window repeats the page's top at the bottom.
  At desktop width it still did over the last ~88 px, so the 10.16 desktop shots are `fullPage` at
  the 900 px viewport (`checkScreen`'s new `fullPage` option, owner's choice): the sticky side bar
  ends at 900 px in them, as it does at the top of the page. The phone shots stretch the viewport as
  before. The story's run saves the 10.5, 10.11b and 10.12b screenshots again too; those were
  restored to their committed versions, unlooked-at changes not kept.
- What the screenshots can't show (the task's known risk): the frame is Chrome's viewer; Firefox's
  and Safari's look different. Android Chrome has no viewer, so a phone or tablet there gets the
  link at any width. Inference, not verified: iPadOS Safari reports a viewer and is `lg` wide in
  landscape, but has drawn a PDF in a frame as its first page only.
- Known shortcut, as the download's: a 404 or 503 from the file route shows its JSON error in the
  frame, the image or the new tab (the comment in `document-detail.tsx` says so).
- Text for sign-off, fi, sv and en (fi and sv drafted by the agent):
  - `documents.detail.original`: "The original" / "Alkuperäinen" / "Originalet"
  - `documents.detail.openOriginal`: "Open the original" / "Avaa alkuperäinen" / "Öppna originalet"
- Evidence: `test_queries_document_file.py` (inline with its header, `no-store` and `nosniff`;
  another value 422; another user's document 404 with and without the parameter; the attachment
  test unchanged), `documents.test.tsx` (the frame with its title and inline `src`; the link with
  `target` and `rel` without a viewer and below `lg`; JPEG and PNG as an image from `lg` and below;
  the regions in order with "The original"; its name in fi and sv; axe in each). `just lint test`
  green (backend 8200 passed, 4 skipped; Vitest 669). `backend/openapi.json` and `schema.d.ts`
  regenerated (`just openapi`, `pnpm gen:api`). Playwright on `just demo-up`: `aleksi.spec.ts` passed:
  the frame's request answers 200, `application/pdf`, `inline`; the frame visible; with the review
  scrolled the original's card stays whole in the 1280 x 720 viewport; the document's review and the
  reviewed document at 1280 and 360 px in both themes with reduced motion, axe and no overflow.
  Screenshots: `docs/tasks/screenshots/10.16-document-{review,reviewed}-{desktop,mobile}-{light,dark}.png`.
- Review (`reviewer`, Opus): nothing blocking. Done: the fit check asserts the page scrolled; the
  shortcut comment covers the frame; `DetailCard`'s unused `className` removed; the iPadOS note
  above. Left: the new tab is announced only by the icon (as the Finlex link); the image's alt
  repeats the card's name; below `lg` a portrait scan is uncapped before the review (the task shows
  images there); the 24rem is measured in English, a longer fi or sv status line could push the
  frame's foot below a short viewport.
- Known risk: axe may scan into the browser's PDF viewer frame, and headless Chrome may draw the
  frame without its viewer; the story then checks the frame's request and answer, and the owner is
  told what the screenshots can't show.

## 10.13 Wrap-up: the stories, both themes, the sign-off

Split (owner, 2026-11-13, with the plan): the stories' checks and the pass over the screens
don't fit one session. 10.13a makes the stories check what the phase criteria ask; 10.13b makes
the pass over the screens, writes the text list and the docs and ticks the criteria. What both
share stays as written here:

- The Aleksi story and the sign-up story in both themes at both widths; the axe runs for every
  page and dialog they visit.
- One pass over all screens for what the single tasks can't see: the same spacing, headers,
  chips and empty states everywhere; nothing left on the old classes.
- The same pass for motion (ADR-0032): entrances and page transitions feel alike on every
  screen, nothing runs twice or on every refetch, the stories pass with reduced motion too.
- The list of new and changed texts in fi, sv and en for the owner; the prototype's README
  says that ADR-0031 and the component page are the reference now.
- `docs/implementation-plan.md` and `STATUS.md` with the outcome.

## 10.13a The stories: both themes, both widths, reduced motion
Status: done
Depends on: 10.3–10.12, 10.14, 10.15, 10.16
Suggested model: sonnet high

- `check()` (`frontend/e2e/support.ts`) runs axe in the light and the dark theme at 1280 and
  360 px with reduced motion, as `checkScreen` does; the Aleksi story's own `checkScreen` moves
  into `support.ts` with its `fullPage` option.
- The Aleksi story also checks the landing page, Keycloak's sign-in form and its logout
  confirmation, the Account menu and the "More" sheet.
- The sign-up story goes on past onboarding: Now's guided start, a first document uploaded (the
  Aleksi decision, replayed on `just demo-up`), then deletes its case file.
- A Playwright project runs both stories with `prefers-reduced-motion: reduce` throughout.
- After a screen has settled, a refetch starts no animation or transition (ADR-0032: nothing
  runs twice or on every refetch).

Files: `frontend/e2e/`, `frontend/playwright.config.ts`, `frontend/playwright.pwa.config.ts`;
`frontend/src/app/(landing)/examples.tsx` for the overflow the new checks found.

Done when:
- [x] The Aleksi story passes twice in a row on `just demo-up`, starting on the landing page
- [x] The sign-up story passes: landing page, account, deal screen, onboarding, Now's guided
  start, a first document uploaded
- [x] Both stories pass in the reduced-motion project
- [x] Every page and dialog the stories visit is checked with axe in both themes at both widths
- [x] `just lint test` green

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots
  (`10.13a-landing-fi-mobile-<light|dark>.png`) on 2026-11-13; no text changed.
- Evidence (2026-11-13, on `just demo-up` in replay): `playwright test aleksi sign-up
  --repeat-each=2`, 8 passed (7.5 min): each story twice in a row in the `default` project and
  twice in `reduced-motion`. `now`, `settings`, `pages` and `landing` (which use the changed
  helpers) 8 passed. `just lint test` green (backend 8200 passed, 4 skipped; Vitest 669 passed).
- What the stories check now: every `check()` is `checkScreen` without screenshots (light and
  dark, 1280 and 360 px, reduced motion, axe, no overflow at 360). Added: the landing page (in
  English at the start and in Finnish at the end), Keycloak's sign-in form, registration form
  and logout confirmation, the "More" sheet (360 px only) and the user menu (1280 px only); the
  sign-up story checks Now's guided start before and after its upload.
- The refetch check (`expectNoMotionOnRefetch`): moves the pointer to the corner, waits for
  every animation on the document's clock to end (delays included; scroll-driven ones excluded),
  dispatches `visibilitychange` (TanStack Query 5.105 refetches stale queries on it; the client
  keeps staleTime 0), waits for the responses' bodies, then two frames, and fails on any
  `animationstart` or `transitionstart`. On an app screen it also asserts that a refetch
  happened, so a later `refetchOnWindowFocus: false` or staleTime can't make it pass on nothing.
- Found by the new checks and fixed: the Finnish landing page overflowed at 360 px: the
  example's amount ("412,00 € kuukaudessa", display size) was held on one line with its origin's
  icon. It now wraps at its plain space; a word joiner keeps the icon with the last word. The
  number and the euro sign keep Intl's no-break space. Screenshots:
  `10.13a-landing-fi-mobile-<light|dark>.png`. No text changed. The app's own `Amount` is also
  `whitespace-nowrap`: whether a Finnish amount fits the decision's stat tile at 360 px is for
  10.13b's pass (the story's decision is in English).
- Not findings: a staggered entrance still in its delay and the pointer's hover on a layer that
  opened under it read as motion on a refetch until the check waited for both; the "Review
  saved." status can mount after the refetch shows "Reviewed", so the story waits for it.
- `just e2e aleksi` now runs the story twice (both projects); `--project=default` runs it once,
  as for the screenshots (`RAINDEER_SCREENSHOTS=1`). `playwright.pwa.config.ts` drops the
  projects, so its run stays the PWA spec alone.
- Reviewer: one blocking item fixed (the chat sheet's own reset dropped reduced motion in the
  reduced-motion project; now `resetMedia`); fixed too: the response bodies awaited with a 10 s
  bound, the refetch asserted on app screens, `transitionstart` watched, the listener removed,
  the logout confirmation and the Finnish landing page checked, the split laid out as 10.12's.

## 10.13b The pass over the screens, the texts, the sign-off
Status: done
Depends on: 10.13a
Suggested model: sonnet high

- One pass over all screens for spacing, headers, chips and empty states, and for motion
  (ADR-0032); nothing left on the old classes. A first grep in 10.13's plan: nine hand-built
  card blocks outside `components/ui`, `ui/badge` in Now, the nav link and the landing page's
  examples, `<h1>` without `PageHeader` on the offline and the landing page (maybe deliberate).
- The list of new and changed texts in fi, sv and en for the owner; the prototype's README says
  that ADR-0031 and the component page are the reference now.
- `docs/implementation-plan.md` and `STATUS.md` with the outcome; every phase criterion ticked
  with its evidence.

Files: `frontend/src/`, `docs/design/prototype/README.md`, `docs/implementation-plan.md`,
`STATUS.md`, `docs/tasks/screenshots/`.

Done when:
- [x] Every phase criterion above is ticked with its evidence
- [x] The owner signed off the texts and the screenshots

Notes:
- Done 2026-11-13 on `phase-10/ui-redesign`. The owner approved the screenshots
  (`10.13b-{now,documents,drafts,benefits-empty,landing}-{desktop,mobile}-{light,dark}.png`) on
  2026-11-13; no text changed.
- The pass (2026-11-13): every screen photographed at 1280 and 360 px in both themes on
  `just demo-up` (the screenshot stories with `RAINDEER_SCREENSHOTS_DIR` set to a scratch folder,
  186 screenshots), compared side by side for headers, spacing, chips, empty states and entrances;
  the seeded Aleksi file also in Finnish at 360 px (Now, Benefits, Timeline, Documents, Your file,
  What if, Drafts and its three decisions): no overflow, and the Finnish amount ("412,00 €") fits
  the decision's stat tile, as 10.13a asked (`type-display-fit` sizes the figure to the tile).
- Found and fixed:
  - Now: a benefit's state was a `Badge`, a document's state plain text; both are the shared
    chips now (`StatusChip` in Benefits' tones, moved to `benefits/benefit-status.ts`;
    `DocumentStatusChip`). The benefit's row puts its name and chip on one line and the amount
    under them: the wider chip wrapped onto a line of its own beside the amount (reviewer).
  - Documents and Drafts: the same hand-built count pill beside a group's heading is
    `Badge variant="count"` (new; on the component page too).
  - Benefits' empty state: its "Go to Documents" was a link styled `font-medium` only and read as
    plain text; it is the primary button, as the empty state's one next step is on Documents.
  - The landing page's deal: hand-built card items are the shared `Card`.
  - The offline page: the only standalone page without an entrance; its mark and the three cards
    now enter in order (`motion-stagger`, as on Welcome). No still screenshot shows it.
- Left as they are, deliberately: What if's saved scenario (`Card interactive`'s classes on a
  `<button>`, commented there) and its option buttons, the radio rows on Welcome, the step rows of
  the guided start, the draft's field row (controls and rows, not cards); the original's frame on
  the document's page (media); the chat panel (a sticky side panel, not a card in the flow); the
  timeline's "Today" marks (placed on the axis); `Badge` in the side bar's counts and on the
  landing page's examples (its purpose); `<h1>` without `PageHeader` on the landing page (the
  hero's display title) and the offline page (one heading per language, each on its own card).
- The motion pass: every screen's content enters with the shared `motion-stagger` or
  `motion-enter` (a grep over the screens; the offline page was the one without), no screen
  writes a keyframe (`type-and-motion.test.ts`), and the stories' refetch check (10.13a) found
  nothing that runs twice. Reduced motion: both stories pass in the
  `reduced-motion` project (below).
- `e2e/support.ts` gained `screenshotDir` (`RAINDEER_SCREENSHOTS_DIR`, else
  `docs/tasks/screenshots`), used by every spec that saves screenshots: the first run of the pass
  showed that the specs' own helpers wrote into `docs/tasks/screenshots` and overwrote six
  signed-off screenshots, which were restored from git.
- The texts: no text is new or changed in 10.13b. The phase's texts, as the diff of
  `frontend/src/messages/{fi,sv,en}` from the phase's base (`657f0bf`) to this commit gives them:
  152 keys added, 6 changed, 16 removed, all three languages alike, each signed off by the owner
  in its task (the task's Notes have the texts); plus the Keycloak theme's
  `infra/keycloak/themes/raindeer/login/messages/messages_{fi,sv,en}.properties` (10.10, signed
  off there). By task:
  - 10.1: added `shell.theme.dark`, `shell.theme.label`, `shell.theme.light`, `shell.theme.system`
  - 10.2: added `shell.account`, `shell.close`, `shell.counts.documents`, `shell.counts.drafts`, `shell.counts.timeline`
  - 10.3: added `documents.upload.formats`, `now.actions.drafts`, `now.actions.whatIf`, `now.attention.empty`, `now.attention.openDocument`, `now.attention.title`, `now.documents.all`, `now.documents.title`, `now.start.document.body`, `now.start.document.title`, `now.start.intro`, `now.start.progress`, `now.start.questions.action`, `now.start.questions.body`, `now.start.questions.title`, `now.start.review.action`, `now.start.review.body`, `now.start.review.reading`, `now.start.review.title`, `now.start.status.done`, `now.start.status.later`, `now.start.status.next`, `now.start.title`; removed `now.comingUp.empty`, `now.drafts.all`, `now.drafts.title`, `now.empty.body`, `now.empty.documents`, `now.empty.onboarding`, `now.empty.title`, `now.findings.empty`, `now.findings.new`, `now.findings.title`
  - 10.4: added `documents.list.all`, `documents.list.filter`, `documents.list.kind.expenses`, `documents.list.kind.housing`, `documents.list.kind.income`, `documents.list.kind.letters`, `documents.list.kind.other`, `documents.list.needsYou`, `documents.status.notRead`, `documents.upload.drop`, `now.start.review.failed`, `provenance.ruleName.appeal_kela_housing_allowance_appeal`, `provenance.ruleName.appeal_kela_toimeentulotuki_reconsideration`, `provenance.ruleName.appeal_kela_yleistuki_appeal`, `provenance.ruleName.appeal_letter_period`, `provenance.ruleName.reply_data_request`; changed `documents.failure.unsupported_type`, `documents.list.empty`, `provenance.command.review_document`, `provenance.rule`, `provenance.ruleTable`
  - 10.5: added `decision.fields.originAll`, `decision.fields.originRest`, `decision.keyValues.by`, `decision.keyValues.daysLeft`, `decision.keyValues.today`, `provenance.inText`, `provenance.legend`, `provenance.sourceMark`, `provenance.sources`
  - 10.6: added `file.correctLabel`, `file.empty.description`, `file.empty.title`, `file.months.caption`, `file.months.hide`, `file.months.month`, `file.months.of`, `file.months.show`, `file.months.value`, `file.summary.nothing`, `file.summary.origin`, `file.summary.values`, `file.summary.waiting`, `file.toCheck`; removed `file.empty`, `file.proposed`
  - 10.8: added `timeline.all`, `timeline.decisionStatus.active`, `timeline.decisionStatus.superseded`, `timeline.dot`, `timeline.earlier`, `timeline.empty.description`, `timeline.empty.title`, `timeline.filter`, `timeline.lane.deadline`, `timeline.lane.decision`, `timeline.lane.document`, `timeline.lane.obligation`, `timeline.lane.reply`, `timeline.list`, `timeline.openDocument`, `timeline.received`, `timeline.strip`, `timeline.todayMark`; changed `timeline.intro`; removed `timeline.empty`
  - 10.9: added `landing.deal.lead`, `landing.deal.title`, `landing.example.badge`, `landing.example.deadline.basis`, `landing.example.deadline.due`, `landing.example.deadline.eyebrow`, `landing.example.deadline.title`, `landing.example.decision.before`, `landing.example.decision.eyebrow`, `landing.example.decision.from`, `landing.example.decision.title`, `landing.example.draft.body`, `landing.example.draft.eyebrow`, `landing.example.draft.title`, `landing.example.note`, `landing.example.title`, `landing.features.deadlines.body`, `landing.features.deadlines.title`, `landing.features.drafts.body`, `landing.features.drafts.title`, `landing.features.explains.body`, `landing.features.explains.title`, `landing.features.reads.body`, `landing.features.reads.title`, `landing.features.title`, `landing.features.whatIf.body`, `landing.features.whatIf.title`, `landing.footer.demo`, `landing.hero.eyebrow`, `landing.hero.how`, `landing.hero.lead`, `landing.hero.title`, `landing.language`, `landing.meta.description`, `landing.meta.title`, `landing.signIn`, `landing.start.documents.body`, `landing.start.documents.title`, `landing.start.questions.body`, `landing.start.questions.title`, `landing.start.signIn.body`, `landing.start.signIn.title`, `landing.start.title`
  - 10.10: added `landing.createAccount`
  - 10.11a: added `benefits.empty.description`, `benefits.empty.title`, `benefits.reproduction.chip.differs`, `benefits.reproduction.chip.matches`, `benefits.reproduction.chip.none`, `whatIf.saved.totalLabel`; removed `benefits.empty`, `whatIf.saved.total`
  - 10.11b: added `drafts.empty.description`, `drafts.empty.title`, `drafts.status.step.current`, `drafts.status.step.done`; removed `drafts.empty`
  - 10.12a: added `onboarding.setup.documents`, `onboarding.setup.done`, `onboarding.setup.label`, `onboarding.setup.preferences`, `onboarding.setup.questions`, `settings.reading.title`
  - 10.12b: added `documents.detail.document`
  - 10.16: added `documents.detail.openOriginal`, `documents.detail.original`
- Evidence (2026-11-13, on `just demo-up` in replay): `playwright test aleksi sign-up
  --repeat-each=2`, 8 passed (7.4 min): each story twice in a row in the `default` project and
  twice in `reduced-motion`, every page and dialog checked with axe in both themes at 1280 and
  360 px (10.13a's `check()`); `foundations` 18 passed (reduced motion leaves only opacity, page
  transitions included); the screenshot specs (`aleksi sign-up documents drafts landing now pages
  settings timeline what-if your-file shell keycloak-theme`, `default` project) 28 passed.
  `just lint test` green (backend 8200 passed, 4 skipped; Vitest 669 passed); after the
  reviewer's fixes, which touched the frontend only, `just lint test-frontend` green again
  (Vitest 669 passed).
- Screenshots of the screens that changed: `10.13b-{now,documents,drafts,benefits-empty,landing}-
  {desktop,mobile}-{light,dark}.png`.
- Reviewer: nothing blocking. Fixed: Now's benefit row (the chip wrapped under the amount), the
  count badge on the component page, `||` for an empty `RAINDEER_SCREENSHOTS_DIR`, the Benefits
  test asserting the button's classes instead of the whole class string, an import's order. The
  deliberate exceptions recorded above.
