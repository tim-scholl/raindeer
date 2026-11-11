# ADR-0031: Design system v2 — brand palette, light and dark theme, motion

- Status: Proposed (the directions are the owner's, 2026-11-11: `#9284D9` as the accent, the
  progress-review deck as colour inspiration, a dark theme, subtle motion; the token values are
  fixed in task 10.1 after the owner's review of the component page)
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

The navy and card values are read off the deck's pages by eye; task 10.1 takes the exact ones.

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
