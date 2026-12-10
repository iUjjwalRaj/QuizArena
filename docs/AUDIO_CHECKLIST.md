# QuizArena Audio Asset Checklist

Exact 1:1 inventory derived from [`frontend/assets/audio/manifest.json`](file:///Users/ujjwalraj/Desktop/QuizArena/frontend/assets/audio/manifest.json).

- **Supported browser decoding formats:** `.ogg` (manifest default), `.mp3`, `.wav`, or `.m4a` decoded by Web Audio API `AudioContext.decodeAudioData()`.
- **Important:** All 12 original QuizUp 2.0 asset files are currently **`missing`** because licensed production files from the discontinued service are not bundled, and no generic oscillator beeps are substituted.

| Cue Name (`id`) | Required Filename (`frontend/assets/audio/...`) | Supported Formats | Triggering Game Event | Behaviour | Identified Reference | Current Asset Status |
|---|---|---|---|---|---|---|
| `music_singleplayer` | `quizup_2_singleplayer.ogg` | `.ogg` (or `.mp3` / `.wav`) | Solo practice active gameplay | Loop (`fade_in: 250 ms`, `fade_out: 300 ms`, gain `0.42`, `loop_start_sec`/`end_sec` unset) | QuizUp 2.0 single-player music (fan ref `4:58`) | **missing** |
| `music_battle` | `quizup_2_battle.ogg` | `.ogg` (or `.mp3` / `.wav`) | Multiplayer duel active gameplay (`countdown` through round 7) | Loop (`fade_in: 200 ms`, `fade_out: 300 ms`, gain `0.45`, `loop_start_sec`/`end_sec` unset) | QuizUp 2.0 battle music (fan ref `10:07`) | **missing** |
| `music_win` | `quizup_2_win.ogg` | `.ogg` (or `.mp3` / `.wav`) | Authoritative match result: `win` / `forfeit_win` | One-shot stinger (`loop: false`, `fade_in: 120 ms`, `fade_out: 400 ms`, gain `0.50`) | QuizUp 2.0 win music (fan ref `12:32`) | **missing** |
| `music_loss` | `quizup_2_loss.ogg` | `.ogg` (or `.mp3` / `.wav`) | Authoritative match result: `loss` / `forfeit_loss` | One-shot stinger (`loop: false`, `fade_in: 120 ms`, `fade_out: 400 ms`, gain `0.50`) | QuizUp 2.0 loss music (fan ref `13:27`) | **missing** |
| `music_draw` | `quizup_2_draw.ogg` | `.ogg` (or `.mp3` / `.wav`) | Authoritative match result: `draw`, `canceled`, or `practice` | One-shot stinger (`loop: false`, `fade_in: 120 ms`, `fade_out: 400 ms`, gain `0.50`) | QuizUp 2.0 draw music (fan ref `14:17`) | **missing** |
| `sfx_ui_tap` | `sfx_ui_tap.ogg` | `.ogg` (or `.mp3` / `.wav`) | Primary topic / mode navigation tap | One-shot SFX (`loop: false`, gain `0.65`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_match_found` | `sfx_match_found.ogg` | `.ogg` (or `.mp3` / `.wav`) | Server confirms opponent paired or friend room started | One-shot SFX (`loop: false`, gain `0.75`, keyed `${matchId}:found`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_countdown_tick` | `sfx_countdown_tick.ogg` | `.ogg` (or `.mp3` / `.wav`) | `3-2-1` pre-match countdown tick | One-shot SFX (`loop: false`, gain `0.60`, keyed `${matchId}:cd:${sec}`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_answer_lock` | `sfx_answer_lock.ogg` | `.ogg` (or `.mp3` / `.wav`) | Server confirms answer acceptance (neutral, pre-reveal) | One-shot SFX (`loop: false`, gain `0.70`, keyed `${matchId}:r${round}:lock`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_correct` | `sfx_correct.ogg` | `.ogg` (or `.mp3` / `.wav`) | Server reveals player answered correctly | One-shot SFX (`loop: false`, gain `0.80`, keyed `${matchId}:r${round}:reveal`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_wrong` | `sfx_wrong.ogg` | `.ogg` (or `.mp3` / `.wav`) | Server reveals player answered incorrectly | One-shot SFX (`loop: false`, gain `0.80`, keyed `${matchId}:r${round}:reveal`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
| `sfx_time_up` | `sfx_time_up.ogg` | `.ogg` (or `.mp3` / `.wav`) | Server reveals round ended with no player answer | One-shot SFX (`loop: false`, gain `0.75`, keyed `${matchId}:r${round}:reveal`) | QuizUp 2.0 sound effects (fan ref `20:57`) | **missing** |
