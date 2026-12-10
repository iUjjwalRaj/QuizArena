# QuizUp 2.0 Reference Measurements & Baseline

This document records the exact visual, layout, motion, and audio observations used for QuizArena's classic **QuizUp 2.0-era** reconstruction.

> **Scope & Academic Notice:** QuizArena is an independent academic prototype recreating the recognizable classic QuizUp 2.0 interaction style, not an official restored QuizUp service.

---

## 1. Inspected Reference Sources

| Source | Type | Inspection Status | Notes |
|---|---|---|---|
| `https://cdn.gsmarena.com/pics/15/05/quizup-update/gsmarena_001.jpg` | Press screenshot montage (Topic detail, Centre Duel, People filter) | **Downloaded & pixel-measured** (`660×393`) | Primary baseline for Duel screen, Topic charcoal header, and Browse/Social bar. |
| `https://cdn.teknoticias.pt/uploads/226d98f90811514d032313ccde6106fc90a3f8f8.png` | Press screenshot montage (Browse Topics, Results, Profile) | **Downloaded & pixel-measured** (`1600×800`, 3 panels of `423×750`) | Primary baseline for Results stage, Browse Topics grid, and Profile header. |
| `https://www.youtube.com/watch?v=7j66pZqbifQ` | Official 2015 promo (*QuizUp – Come at me – 2015*) | **oEmbed metadata checked; video stream not playable** | Promotional soundtrack is not assumed to be native gameplay audio. |
| `https://www.youtube.com/watch?v=mrBTA9_ysBQ` | Fan upload (*QuizUp 1.0 + 2.0 - Entire Soundtrack and all sounds*) | **oEmbed metadata checked; audio stream not playable** | Uploader timestamps (`4:58` single-player, `10:07` battle, `12:32` win, `13:27` loss, `14:17` draw, `20:57` SFX) treated as reference labels only, not verified asset inventory. |
| MDN Web Docs Autoplay Guide | Web Audio API autoplay best practices | **Consulted** | `AudioContext` created/resumed on genuine user gesture (`pointerdown` / `keydown` / Play CTA). |

---

## 2. Measured Visual Tokens (Normalized to 390 px Content Width)

All phone bezels and iOS status bars were excluded before measuring.

### Typography
- **Original typeface status: Unverified.** Hoefler & Co. (`https://www.typography.com`) lists QuizUp in general app-licensing showcase posts mentioning multiple ScreenSmart families (Whitney SSm, Sentinel SSm, Gotham SSm) across several mobile apps, without confirming which specific typeface QuizUp 2.0 used on its duel and results screens.
- **Local substitute (zero CDN/remote font calls):** `"Avenir Next", "Avenir", "Century Gothic", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` with tabular numerals (`font-variant-numeric: tabular-nums`) on timers and scores.

### Duel Screen (Centre Phone of `gsmarena_001.jpg`)
- **Canvas background:** Pure black `#000000`, full-bleed (no rounded outer container, no bottom nav).
- **Top timer bar:** Full-width horizontal cyan strip `#13AECA` (`4 px` tall) shrinking across the round.
- **Side score edge bars:** `4 px` vertical bars pinned to the left edge (`#16C87A` green for self) and right edge (`#E75C5F` coral-red for opponent), rising smoothly in proportion to revealed cumulative score.
- **Top HUD:**
  - Left player: `44 px` circular portrait with `2 px` white ring, white name (`13–14 px`, truncated cleanly), green score `#4DBB77` (`18–20 px` bold) with inline reveal bonus (`+18`).
  - Center: `TIME LEFT` uppercase micro-label (`10 px`, `#13AECA`) above countdown integer (`20 px` bold `#13AECA`).
  - Right player: opponent name right-aligned, red score `#F16365`, `44 px` white-ringed portrait.
- **Question area:** Centered white prompt (`20–24 px` medium/semibold) in the upper-middle field; optional media image sits below the prompt **only** when a question actually carries an image (omitted for text-only questions).
- **2×2 Answer Grid:**
  - Neutral options: crisp `#FFFFFF` fill, dark charcoal ink `#22252A`, `6 px` border radius, `10 px` grid gap, `>= 56 px` min height, wrapping cleanly for longer answers.
  - Accepted selection (before server reveal): subtle cyan outline/tint (`#E6F9FC` / `#13AECA` border) + locked indicator without leaking correctness.
  - Server reveal feedback: correct option `#017C45` with white text; wrong chosen option `#9A3334` with white text; subtle inward edge triangles indicating left/right player choices where visible.

### Results Stage (Centre Panel of `226d98f9...png`)
- **Stage background:** `#040707` near-pure black, full screen without white card wrapper or bottom nav.
- **Header:** Muted gray uppercase `RESULTS` (`#7A7D80`) above crisp white topic title.
- **Outcome heading:** Bold uppercase `YOU WIN!` (`38–42 px`, tight tracking) with linear violet-to-coral gradient (`#8571B3 -> #A96AAC -> #D75E8F -> #F15E4F`). Honest variants: red-coral tint for loss, cool slate/teal-white for draw/canceled/practice.
- **Portrait duel row:**
  - `104–120 px` circular portraits (`5 px` ring: green `#4DBB77` for winner/self lead, coral-red `#F16365` for opponent/loss; neutral ring on draw).
  - Scores (`26–28 px` bold tabular) flanking the portraits; crisp white lightning bolt separator (`22 px`) centered between portraits.
  - Player nicknames (`14 px` bold, green/red matching rings) and genuine QuizArena category tier/XP underneath (never fabricating QuizUp levels or titles).
- **Outcome line:** Short honest summary beneath portraits (no fabricated streak banner).
- **Three vertically stacked action buttons** (`~82%` width / `340 px` max, `6 px` radius, generous `>= 56 px` height):
  1. Primary Coral `#F05557` (`Rematch` — genuine two-player consent)
  2. Secondary Dark Red `#881F24` (`Another Opponent` — fresh same-topic queue)
  3. Neutral Gray `#666667` (`View Results` — opens earned XP, tier progress, and 7-question answer review)

### Browse, Topic Detail, & Profile
- **Coral top header:** `#F05557` with crisp white title (`20 px` bold), action icons on right.
- **White browse canvas:** `#FFFFFF` background with bold section headings (`20–22 px`), `18 px` rounded-square colorful topic tiles, clean two-line labels below tiles.
- **Dark charcoal Topic / Profile header:** `#3D3D3D` upper band featuring large rounded-square topic icon (or white-ringed circular portrait) and white/coral pills.
- **Phone bottom bar:** `#FFFFFF` bar with subtle top border and centered circular coral (`#F05557`) lightning-bolt play emblem.

---

## 3. Motion & Audio Unresolved / Inferred Details

Because the two YouTube reference streams (`7j66pZqbifQ`, `mrBTA9_ysBQ`) cannot be downloaded or auditioned in this environment:
1. **Motion transitions marked as inferred:**
   - Entrance timing of portraits/lightning bolt on Results (~240 ms ease-out), 2×2 answer reveal cross-fade (~140 ms), and score edge-bar height fill (~280 ms) are implemented cleanly and gated behind `prefers-reduced-motion: reduce`, but exact frame-by-frame QuizUp 2.0 easing curves are unverified until user gameplay footage is supplied.
2. **Audio assets status:**
   - No licensed original QuizUp 2.0 `.mp3`/`.ogg`/`.wav` files are bundled.
   - `frontend/js/audio.js` and `frontend/assets/audio/manifest.json` implement the full Web Audio API state machine, gesture unlock, persistent mute/volume settings, event deduplication across polls/reloads, and view transitions. All 12 cue slots are honestly marked `"status": "missing"` in `manifest.json` (placeholder cues disabled by default so generic beeps are never falsely passed off as QuizUp audio).
