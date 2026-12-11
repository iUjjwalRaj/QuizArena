# QuizArena Audio Assets

QuizArena's centralized audio system (`frontend/js/audio.js`) loads `manifest.json` (`version: quizarena-original-1.0`) and drives all music and sound-effect events without blocking gameplay or downloading audio files while muted.

All **12/12** planned cues are built and marked `"status": "ready"` in dual browser-optimized formats (`.ogg` Opus primary + `.mp3` fallback for Safari/iOS).

## Production Assets Ready (`frontend/assets/audio/`)

- `menu-theme.ogg` / `menu-theme.mp3` (`music_menu`, 34.916s loop)
- `battle-theme.ogg` / `battle-theme.mp3` (`music_battle`, 29.552s loop)
- `victory.ogg` / `victory.mp3` (`music_win`, 8.346s)
- `defeat.ogg` / `defeat.mp3` (`music_loss`, 8.856s)
- `draw.ogg` / `draw.mp3` (`music_draw`, 3.681s)
- `match-found.ogg` / `match-found.mp3` (`sfx_match_found`, 1.937s)
- `countdown.ogg` / `countdown.mp3` (`sfx_countdown_tick`, 0.14s)
- `answer-select.ogg` / `answer-select.mp3` (`sfx_answer_select`, 0.151s)
- `correct-answer.ogg` / `correct-answer.mp3` (`sfx_correct`, 3.19s)
- `incorrect-answer.ogg` / `incorrect-answer.mp3` (`sfx_wrong`, 0.707s — synthesized)
- `time-expired.ogg` / `time-expired.mp3` (`sfx_time_up`, 0.867s — synthesized)
- `tier-promotion.ogg` / `tier-promotion.mp3` (`sfx_tier_promotion`, 4.137s)

Generated reproducibly via `scripts/process_audio_masters.py` (10 AI masters) and `scripts/synthesize_remaining_sfx.py` (2 synthesized SFX); full mastering parameters and rights disclosure are recorded in `docs/AUDIO_PRODUCTION_REPORT.md`.
