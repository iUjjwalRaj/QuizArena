# QuizArena Design & Visual System (Classic QuizUp 2.0 Baseline)

See [docs/QUIZUP_REFERENCE.md](file:///Users/ujjwalraj/Desktop/QuizArena/docs/QUIZUP_REFERENCE.md) for full pixel measurements and reference source notes.

## 1. Visual Registers

1. **Browse, Topic, & Profile Register**:
   - Coral top header `#F05557` with crisp `#FFFFFF` text and audio controls.
   - White browse canvas `#FFFFFF` (`--bg-browse`) with dark charcoal ink `#22252A` (`--ink-dark`) and muted slate `#666A73` (`--ink-muted`).
   - Dark charcoal hero band `#3D3D3D` on Topic Detail and Profile screens.
   - Vibrant rounded-square topic tiles (`18 px` radius) using distinct per-topic hues (`#2596BE`, `#D47A34`, `#1B9E6E`, `#E06246`, `#CC4962`, `#5A6FA8`).
   - Classic white phone bottom bar (`< 768 px`) with centered circular coral lightning-bolt emblem.
2. **Duel Register (`#000000` full-bleed)**:
   - Centered `500 px` column without outer cards or bottom navigation.
   - Top horizontal `4 px` cyan timer bar `#13AECA` + left (`#16C87A`) and right (`#E75C5F`) `4 px` vertical score edge bars.
   - Top HUD: `44 px` circular white-ringed avatars, green/red scores, centered cyan `TIME LEFT` + integer.
   - Centered white prompt; optional media slot rendered only when a question supplies an image.
   - `2 × 2` neutral `#FFFFFF` answer buttons (`6 px` radius, `#22252A` ink); cyan tint `#E5F8FC` for accepted selection before reveal; `#017C45` green and `#9A3334` dark red with inward left/right player-pick edge notches on server reveal.
3. **Results Stage (`#040707` full-bleed)**:
   - Centered `460 px` stage without white container or bottom navigation.
   - Muted `RESULTS` + topic title + uppercase outcome heading (`YOU WIN!` violet-to-coral gradient `#8571B3 -> #A96AAC -> #D75E8F -> #F15E4F`).
   - Circular portraits (`5 px` green `#4DBB77` / red `#F16365` rings) flanked by scores with central white lightning bolt, nicknames, genuine tier/XP, and 3 vertically stacked action buttons: `#F05557` (`Rematch`), `#881F24` (`Another Opponent`), `#666667` (`View Results`).

## 2. Typography & Accessibility

- **Font stack:** `"Avenir Next", "Avenir", "Century Gothic", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` (zero external font requests).
- **Focus & Keyboard:** `3 px` cyan `#13AECA` `:focus-visible` outlines, `1`–`4` answer shortcuts, modal `Escape` closing + focus restoration, and polite `aria-live` announcements without per-tick spam.
- **Reduced Motion:** `@media (prefers-reduced-motion: reduce)` disables non-essential entrance and edge-bar transitions while preserving immediate state, color, and icon feedback.
