# QuizArena Audio Asset Checklist

Exact 1:1 inventory derived from [`frontend/assets/audio/manifest.json`](file:///Users/ujjwalraj/Desktop/QuizArena/frontend/assets/audio/manifest.json) (`version: quizarena-original-1.0`) and documented in [`docs/AUDIO_PRODUCTION_REPORT.md`](file:///Users/ujjwalraj/Desktop/QuizArena/docs/AUDIO_PRODUCTION_REPORT.md).

- **Supported browser decoding formats:** `.ogg` (`libopus` primary) and `.mp3` (`libmp3lame` Safari/iOS fallback), decoded via `AudioContext.decodeAudioData()`.
- **Summary:** **12/12 cues** are **`ready`** (10 mastered from `./QuizArena-Audio-Masters/` via `scripts/process_audio_masters.py` + 2 synthesized original SFX via `scripts/synthesize_remaining_sfx.py`).

| Cue Name (`id`) | Assets (`frontend/assets/audio/...`) | Duration | Triggering Game Event | Behaviour & Gains | Source Master | Current Status |
|---|---|---:|---|---|---|---|
| `music_menu` | `menu-theme.ogg`, `menu-theme.mp3` | `34.916s` | Main menu and non-match browsing screens (Explore, Topic, Rankings, Profile) | Loop (`fade_in: 280 ms`, `fade_out: 320 ms`, gain `0.65`) | `QuizArena - Main Menu Theme.wav` | **ready** |
| `music_battle` | `battle-theme.ogg`, `battle-theme.mp3` | `29.552s` | Active match & solo practice gameplay (rounds 1–7) | Loop (`fade_in: 220 ms`, `fade_out: 300 ms`, gain `0.65`) | `QuizArena - Battle Theme.wav` | **ready** |
| `music_win` | `victory.ogg`, `victory.mp3` | `8.346s` | Authoritative match result: `win` / `forfeit_win` | One-shot stinger (`loop: false`, `fade_in: 100 ms`, `fade_out: 350 ms`, gain `0.72`) | `QuizArena - Victory Theme.wav` | **ready** |
| `music_loss` | `defeat.ogg`, `defeat.mp3` | `8.856s` | Authoritative match result: `loss` / `forfeit_loss` | One-shot stinger (`loop: false`, `fade_in: 100 ms`, `fade_out: 350 ms`, gain `0.72`) | `QuizArena - Defeat Theme.wav` | **ready** |
| `music_draw` | `draw.ogg`, `draw.mp3` | `3.681s` | Authoritative match result: `draw` / `canceled` / `practice` complete | One-shot stinger (`loop: false`, `fade_in: 80 ms`, `fade_out: 300 ms`, gain `0.72`) | `QuizArena - Draw Theme.wav` | **ready** |
| `sfx_match_found` | `match-found.ogg`, `match-found.mp3` | `1.937s` | Server confirms opponent paired or friend room started | One-shot SFX (`loop: false`, gain `0.85`) | `QuizArena - Match Found.wav` | **ready** |
| `sfx_countdown_tick` | `countdown.ogg`, `countdown.mp3` | `0.14s` | Authoritative pre-match countdown tick (`3`, `2`, `1`) | One-shot SFX (`loop: false`, gain `0.85`) | `QuizArena - Match Countdown.wav` | **ready** |
| `sfx_answer_select` | `answer-select.ogg`, `answer-select.mp3` | `0.151s` | Subtle neutral click on player answer choice | One-shot SFX (`loop: false`, gain `0.80`) | `QuizArena - Answer Selection.wav` | **ready** |
| `sfx_correct` | `correct-answer.ogg`, `correct-answer.mp3` | `3.19s` | Server reveals player answered correctly | One-shot SFX (`loop: false`, gain `0.90`) | `QuizArena - Correct Answer.wav` | **ready** |
| `sfx_wrong` | `incorrect-answer.ogg`, `incorrect-answer.mp3` | `0.707s` | Server reveals player answered incorrectly | One-shot SFX (`loop: false`, gain `0.90`) | Original synth (`scripts/synthesize_remaining_sfx.py`) | **ready** |
| `sfx_time_up` | `time-expired.ogg`, `time-expired.mp3` | `0.867s` | Server reveals round deadline expired with no player answer | One-shot SFX (`loop: false`, gain `0.85`) | Original synth (`scripts/synthesize_remaining_sfx.py`) | **ready** |
| `sfx_tier_promotion` | `tier-promotion.ogg`, `tier-promotion.mp3` | `4.137s` | Category tier increased after a completed ranked match | One-shot SFX (`loop: false`, gain `0.90`) | `QuizArena - Tier Promotion.wav` | **ready** |
