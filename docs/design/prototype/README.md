# Prototype screens

Exported from the design canvas "rAIndeer – prototype v1" (September 2026).
Visual and interaction reference for phase 8. Not production code.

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
