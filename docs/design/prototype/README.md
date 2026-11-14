# Prototype screens

Exported from the design canvas "rAIndeer – prototype v1" (September 2026).
Visual and interaction reference for phase 8. Not production code.

**Superseded as the visual reference by phase 10.** From phase 10 on, ADR-0031 (palette, themes,
contrast), ADR-0032 (type, surfaces, motion) and the component page (`/styleguide`, a route that
exists in development only) are the reference. The files here stay as the record of the first
design and of the screens' structure; their colours and the Newsreader serif below are no longer
used.

| File | Screen |
| --- | --- |
| `Main.dc.html` | Now — desktop |
| `Benefits.dc.html` | Benefits — desktop |
| `Timeline.dc.html` | Timeline — desktop |
| `Decision.dc.html` | Decision detail with scoped chat — desktop |
| `WhatIf.dc.html` | What if (take a job) — desktop |
| `Drafts.dc.html` | Drafts and requests — desktop |
| `M_Now.dc.html` | Now — mobile |
| `M_Decision.dc.html` | Decision — mobile |
| `M_WhatIf.dc.html` | What if — mobile |
| `M_Drafts.dc.html` | Drafts — mobile |

## How to read them

- Each file is a canvas artboard: HTML with inline styles, `{{holes}}` filled from a `renderVals()` method in the script block at the bottom, `<sc-if>` / `<sc-for>` for branches and loops.
- They don't run standalone. Take layout, spacing, colours, type and interaction states from them; rebuild with Next.js, Tailwind and shadcn/ui.
- Design tokens used: ground `#F4F1EA`, card `#FFFEFB`, border `#DEDAD0`, text `#1C1F24`, secondary text `#3F444B` / `#5A5F67`, accent `#1D4F91`, warning tint `#FAEFD8` / `#7A4B00`. Type: Newsreader (display, amounts) over Public Sans (UI).
- All amounts, dates and rules in the screens are illustrative, not real benefit calculations.
