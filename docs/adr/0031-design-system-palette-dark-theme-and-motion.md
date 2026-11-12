# ADR-0031: Design system v2 — brand palette, light and dark theme, motion

- Status: Accepted 2026-11-11 (the directions are the owner's: `#9284D9` as the accent, the
  progress-review deck as colour inspiration, a dark theme, subtle motion; the token values were
  fixed in task 10.1 and approved by the owner on the component page the same day, with the cool
  light ground, Inter for the wordmark and the primary's step for its "AI": "Final values" below)
- Date: 2026-11-11

## Context

Phase 8 rebuilt the prototype (`docs/design/prototype/`): a warm paper ground, white cards, one
blue (`#1D4F91`), Newsreader over Public Sans, light only, no motion. The owner's review of the
running app (2026-11-11) found it flat and cluttered in places: long single-column lists of
cards, a provenance pill after every value, digits that look like another typeface, no way to
tell the important from the routine at a glance.

Two causes are in the foundations, not in single screens:
- `globals.css` sets `font-variant-numeric: tabular-nums` on the whole document, so digits in
  running text get table widths.
- The tokens have one accent, one warning tint and no states (success, information, danger), no
  elevation and no motion, so every screen builds its own emphasis from borders and pills.

The brand has moved since the prototype. The progress-review deck (October 2026) uses a dark
navy ground, grey cards, the purple `#9284D9` with lavender tints, an indigo for section
breaks, and writes the "AI" in "rAIndeer" in the purple. It has no blue.

Contrast of `#9284D9`, computed with the WCAG formula:

| Pair | Ratio | AA text (4.5) | AA non-text (3) |
| --- | --- | --- | --- |
| `#9284D9` on the light card `#FFFEFB` | 3.19 | fails | passes |
| `#9284D9` on the paper ground `#F4F1EA` | 2.85 | fails | fails |
| white on `#9284D9` | 3.22 | fails | — |
| text `#1C1F24` on `#9284D9` | 5.13 | passes | — |
| `#9284D9` on a deck-like navy `#16182A` | 5.45 | passes | passes |
| `#9284D9` on a deck-like card `#2A2B33` | 4.37 | fails | passes |
| a darker step `#5B4BB7` on `#FFFEFB` | 6.64 | passes | passes |
| white on `#5B4BB7` | 6.70 | passes | — |

The navy and card values were read off the deck's pages by eye; task 10.1 took the exact ones from
the deck's PPTX theme (`rAIndeer_Progress_Review_V4.pptx` on `origin/doc/progress-review`) and
checked them on the rendered PDF: ground `#161826`, card `#292B31`, purple card `#2B2741`, text
`#E9E9ED`, lavender `#D2CEFD`, indigo `#262A60`, greys `#3F424D` and `#595D6C`. "Final values" has
the ratios the test computes.

## Decision

**Palette.**
- `#9284D9` is the brand colour (`--brand`) in both themes. The blue `#1D4F91` is retired,
  from the tokens, the icon and the web manifest.
- A token's role decides which step of the purple it takes, so the rule above is never broken:
  - Dark theme: the brand colour itself is the primary: links, the active state, and primary
    buttons with a dark label. On cards, text in the brand hue uses a lighter tint.
  - Light theme: text, links and primary buttons use a darker step of the same hue (proposed
    `#5B4BB7`, white label); `#9284D9` is for fills under dark text, the active indicator,
    icons' grounds, charts, illustration and the "AI" of the wordmark at display sizes.
- State colours with a foreground each, in both themes: success, information, warning, danger.
  A state is never told by colour alone: an icon or a word goes with it (WCAG 1.4.1).
- Binding rule, checked by a test over the token values: text and control labels reach 4.5:1
  on every ground they are used on, non-text marks and focus rings 3:1, in both themes.
- No colour is written outside `globals.css`, the web manifest and the Keycloak theme
  (ADR-0030). Components use tokens.

**Themes.**
- Two themes, light and dark. The dark theme follows the deck: navy ground, raised grey cards,
  lavender tints. The light theme keeps a calm, paper-like ground; whether that stays the warm
  paper or moves to a cooler neutral that sits better with the purple is chosen by the owner on
  the component page of task 10.1.
- The default follows the system (`prefers-color-scheme`). The user can choose light, dark or
  system in Settings and in the user menu. The choice is a cookie the root layout reads, like
  the locale's, so the server renders the right theme and nothing flashes. It is not an API
  preference: a presentation setting gets no command.
- The exports (PDF, DOCX) and the emails are unchanged.

**Type and numbers.**
- Newsreader for headings and for display figures; Public Sans for everything else, values in
  running text included.
- Tabular figures only where numbers align in columns (tables, amount columns), through a
  utility class. The document-wide rule is removed.

**Density and emphasis.**
- A value's origin in running text is marked on the value (an underline style and a small icon
  per origin, opening the same provenance drawer), not by a pill after it. Pills stay where a
  value stands alone (a row, a tile). The origin stays visible and reachable for every value
  (product principle; AGENTS.md rule 7).
- One elevation scale, one radius scale, one spacing rhythm; a small set of shared components
  (card, stat tile, status chip, empty state, skeleton, segmented control, page header) that
  every screen uses instead of its own classes. Components come from shadcn/ui as source; one
  that needs a new package is the owner's approval, as before.

**Motion.**
- CSS only, with what the manifest already has (`tw-animate-css`): no animation library.
- Short and functional: 120 to 240 ms, for a press, a hover lift, a drawer or sheet, a list
  entering, a skeleton. No looping decoration, no parallax, nothing that delays an action.
- `prefers-reduced-motion: reduce` turns all of it off except opacity changes; a test checks it.

**Reference.**
- The component page (a route that exists in development only) and this ADR are the visual
  reference from phase 10 on. `docs/design/prototype/` stays as the record of the first design
  and of the screens' structure.

## Consequences

- The app reads as one product with the deck and the landing page.
- Every screen is checked in two themes: the axe runs and the screenshots double.
- The purple can't be used freely in the light theme; the token names carry the rule so a
  screen doesn't have to know it.
- Text that says "blue" or relies on the old accent has none to change; the icon, the PWA
  icons and the manifest's colours are regenerated.
- Removing the document-wide tabular figures changes the width of every number in running
  text; tables and amount columns need the utility or they stop aligning.
- A theme cookie joins the locale cookie; neither holds personal data.

## Alternatives considered

- `#9284D9` as the primary in the light theme with white labels: 3.2:1, below AA for text.
- Keeping the blue and adding the purple as a second accent: two brand hues, and the deck has
  no blue.
- Dark only, like the deck: letters and long explanations are read in daylight too, and the
  exports are light.
- The theme as an API preference next to the locale: a command and a migration for a setting
  no engine or agent needs.
- An animation library: a dependency for what transitions and keyframes do.

## Final values (task 10.1, owner, 2026-11-11)

The tokens are in `frontend/src/app/globals.css`, each colour as `light-dark(<light>, <dark>)`;
`frontend/src/app/design-tokens.test.ts` checks the rule above for every pair in use, in both
themes. Ratios are WCAG contrast.

| Token | Light | Dark | Ratios (light / dark) |
| --- | --- | --- | --- |
| `--background` | `#F3F3F8` (cool neutral) | `#161826` (deck ground) | |
| `--card` | `#FFFFFF` | `#292B31` (deck card) | |
| `--popover` | `#FFFFFF` | `#30323A` | |
| `--muted`, `--secondary` | `#EAEAF1` | `#33353D` | |
| `--accent` (hover) | `#E1E1EB` | `#373A44` | |
| `--sidebar` | `#EAEAF1` | `#1E2030` | |
| `--foreground` | `#161826` | `#E9E9ED` | on card 17.6 / 11.7 |
| `--muted-foreground` | `#5A5F67` | `#A9ACBA` | on card 6.4 / 6.3 |
| `--brand` | `#9284D9` | `#9284D9` | a mark on cards; label `#161826` 5.5 |
| `--primary` | `#5B4BB7` | `#A89DE3` | on card 6.7 / 5.8; label white 6.7 / `#161826` 7.2 |
| `--brand-subtle` / foreground | `#ECE9FA` / `#4A3C9E` | `#2B2741` / `#D2CEFD` | 7.2 / 9.5 |
| `--wordmark-ai` | `#5B4BB7` | `#9284D9` | large text, 3:1 on every ground |
| `--success` / foreground | `#E3F2E8` / `#1E6B3A` | `#1F3A2C` / `#7FD4A0` | 5.6 / 7.0 |
| `--info` / foreground | `#E5ECF8` / `#2F4F9A` | `#1F2A4A` / `#9DB8F2` | 6.5 / 7.1 |
| `--warning` / foreground | `#FAEFD8` / `#7A4B00` | `#3A2E14` / `#F2C46B` | 6.5 / 8.2 |
| `--danger` / foreground | `#FBE6E4` / `#B42318` | `#43201F` / `#F59B93` | 5.5 / 6.8 |
| `--border` (decorative) | `#DCDCE6` | `#3F424D` | |
| `--input` (control boundary) | `#827D90` | `#7A7E90` | 3:1 on every ground |
| `--ring` | the primary | the primary | |

Changes against the decision above, each approved with the page:
- The dark primary is `#A89DE3`, a lighter step than the brand: `#9284D9` reaches only 4.40 on
  the deck's card and 4.26 on the hover ground, so as link text on a card it would fail. The
  brand colour stays for marks, the logo's tips and fills.
- The wordmark's "AI" takes `--wordmark-ai`, the primary's step in the light theme: the brand
  colour reaches 2.9:1 on the light ground. WCAG exempts logotypes, but axe can't tell, and every
  page with the logo would report it.
- The light ground is the cool neutral; the warm paper is retired with the blue. Shadows give
  elevation in the light theme; in the dark one the lighter surface does.
- The wordmark is set in Inter 500 (the logo file's typeface), loaded for it only; the rest of
  the app stays in Public Sans and Newsreader.
- `--input` was raised to 3:1: the prototype's `#CFCABD` reached 1.45, below WCAG 1.4.11.

How the themes are built: the root layout writes `data-theme` from the cookie `raindeer_theme`
(`light` or `dark`; no cookie follows the system through `color-scheme: light dark`). Tailwind's
CSS pipeline (Lightning CSS) turns `light-dark()` into variables that resolve where a token is
declared, so the tokens are declared on `:root` and again on every `[data-theme]` element; a
region with its own theme (the component page's panels) gets its own values. Reduced motion is
`frontend/src/app/reduced-motion.css`, imported after `globals.css`, because Tailwind writes the
theme's keyframes at the end of that file and the later keyframes of a name win.

Motion: `--motion-fast` 120 ms, `--motion-base` 180 ms, `--motion-slow` 240 ms, `ease-standard`
`cubic-bezier(0.2, 0, 0, 1)`. Spacing: `gutter` 1 rem, `stack` 0.75 rem, `card` 1.25 rem,
`section` and `page` 2 rem. Radius: `--radius` 0.625 rem and the scale from it. Elevation: three
steps (`shadow-xs`/`sm`, `shadow-md`, `shadow-lg`) from `--shadow-color`.

The icons (`frontend/public/icons/`) are built from the mark by `frontend/scripts/build-icons.mjs`
on the dark ground; the favicon's strokes are 1.35 times the file's, so the mark holds at 16 px.
The web manifest: `background_color` `#F3F3F8`, `theme_color` `#161826`.

## Amendments

**2026-11-12 — type and motion are ADR-0032's (task 10.14).** "Type and numbers" and "Motion"
above are replaced, and "Density and emphasis" is added to, by ADR-0032 (the design refresh):
Manrope for headings and display figures over Inter in place of Newsreader over Public Sans, a
type scale, card heads and depth, and motion up to 400 ms an element with page transitions.
The palette, the contrast rule, the themes and the rule that no colour is written outside the
tokens stand as they are; "Final values" above stays right for the colours, the spacing, the
radius and the three shorter motion steps.
