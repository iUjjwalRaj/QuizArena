# QuizArena Audio Assets

QuizArena's centralized audio system (`frontend/js/audio.js`) loads `manifest.json` and drives all QuizUp 2.0 music and sound-effect events without blocking gameplay if files are absent.

Because original licensed QuizUp 2.0 audio assets are not publicly redistributed in this repository, every cue in `manifest.json` is currently marked `"status": "missing"`, and QuizArena intentionally **does not** substitute generic oscillator beeps.

## Supplying Cleared Local Audio Files

To audition with cleared original or locally approved QuizUp 2.0 `.ogg` (or `.mp3`/`.wav`) files, place them in this directory (`frontend/assets/audio/`) matching the paths in `manifest.json`:

- `quizup_2_singleplayer.ogg`
- `quizup_2_battle.ogg`
- `quizup_2_win.ogg`
- `quizup_2_loss.ogg`
- `quizup_2_draw.ogg`
- `sfx_ui_tap.ogg`
- `sfx_match_found.ogg`
- `sfx_countdown_tick.ogg`
- `sfx_answer_lock.ogg`
- `sfx_correct.ogg`
- `sfx_wrong.ogg`
- `sfx_time_up.ogg`

If trimmed seamless loops are verified for `quizup_2_battle.ogg` or `quizup_2_singleplayer.ogg`, set `loop_start_sec` and `loop_end_sec` and update `status` to `"verified original"` or `"supplied reference"` in `manifest.json`.
