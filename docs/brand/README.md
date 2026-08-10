# OpenRx brand assets

## The mark

An **℞ breaking out of an open ring**. The ring is the O of *Open* — deliberately
unclosed, because the product's argument is that the evidence is public and
traceable rather than sealed inside a label PDF. The prescription leg doesn't sit
inside the ring; it leaves through the gap.

Drawn as strokes, not fills — the same hairline language as the UI.

## Construction

Everything derives from the stroke weight. On a 64-unit canvas with `s = 4`:

| Element | Value | Derivation |
|---------|-------|------------|
| Stroke `s` | 4 | 6.25% of canvas |
| Ring radius | 20 | `5s`, centred on (32, 32) |
| Stem | x = 25, y 23 → 41 | height 18 |
| Bowl radius | 4.5 | depth 9 — stem is exactly twice it |
| Leg origin | (25, 32) | the bowl / stem junction, true R anatomy |
| Leg angle | 38° | shallow enough to clear the ring with room to spare |
| Leg exit | 50.4° | where the leg centreline crosses `r = 20` |
| Gap centre | 50.4° | centred on the exit, not chosen by eye |
| Gap width | 46° | leg thickness + `s` clearance each side + two round caps |
| Tick | `1.6s`, ⊥ to leg | midpoint of the leg's run inside the ring |
| Clear space | `2.5s` | 10 units on all four sides |

### The air rule

**No two strokes come closer than `s`.** One rule, enforced in two places:

1. **Letterform to ring.** Stem and bowl centrelines stay within `r = 12`, so
   their ink reaches `r = 14`. The ring's inner ink edge sits at `r = 18`. The
   band between them is `4 = s` of air. Measured at the tightest point — the
   stem's end caps — the real clearance is 4.6.
2. **Leg to ring.** The gap width is computed from the leg's own angular
   thickness at `r = 20`, plus `s` of clearance on each side, plus the ring's two
   round caps. The leg therefore passes through dead centre with one stroke of
   air either side.

Because both are expressed in stroke widths, the clearances hold at any size —
but only at the weight they were solved for. **Changing the stroke means
re-deriving the gap**; a heavier stroke eats the air from both sides at once.
This is why `openrx-mark-reduced.svg` has different arc endpoints rather than
just a thicker `stroke-width`.

The leg's tip stops just inside the ring's bounding box, keeping the silhouette
square.

## Files

| File | Stroke | Use |
|------|--------|-----|
| `openrx-mark.svg` | 4 | Primary mark — 24 px and above |
| `openrx-mark-reduced.svg` | 5 | 16–24 px — tick dropped, gap re-derived |
| `openrx-lockup.svg` | 4 | Mark + wordmark — nav, landing page, video title card |
| `../../frontend/public/favicon.svg` | 5 | Browser tab (reduced, explicit colors + dark-mode override) |

## Rules

- **Color** — `currentColor`, so it inherits `--ink` (`#0d0d0d`) and inverts
  cleanly on dark. Never fill it with an accent; the UI is monochrome by design.
- **Minimum size** — 24 px for the full mark, 16 px for the reduced one, 96 px
  wide for the lockup. Below 96 px, drop the wordmark. Below 16 px the ring
  starts to fill in — use the wordmark or a solid-background app icon instead.
- **Don't** close the ring, rotate the mark, move the gap away from the leg,
  change the stroke without re-deriving the gap, or make the tick horizontal —
  a horizontal bar across a letterform reads as *strikethrough*, which is the
  wrong signal for a medication product.

## Wordmark

Plus Jakarta Sans (already loaded in `frontend/index.html`) — `Open` at 400,
`Rx` at 600, `-0.5` letter-spacing, no space between the words. The weight shift
does the work; there is no color change.

**Before shipping externally,** convert the `<text>` element in
`openrx-lockup.svg` to outlines so the lockup doesn't depend on a font load.
