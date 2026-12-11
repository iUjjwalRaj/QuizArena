# QuizArena Original Audio Production Report

This report documents the inspection, extraction, editing, mastering, loudness targets, and unresolved gaps for QuizArena's AI-generated audio pack produced from `./QuizArena-Audio-Masters/` using [`scripts/process_audio_masters.py`](../scripts/process_audio_masters.py).

---

## 1. Origin & Usage Rights Note

- **Origin:** All 11 master WAV files (`48000 Hz`, 16-bit PCM, stereo, ~192 MB total) in `./QuizArena-Audio-Masters/` were user-supplied AI music/audio generations created specifically for the QuizArena mini-project.
- **Generator & Rights Disclosure:** The exact AI generator name and commercial/public license tier were **not recorded inside the WAV metadata** (`RIFF` chunks only contain generic PCM headers; `ffprobe` / `scipy.io.wavfile` found no embedded generator tags). Before wider public redistribution outside this academic project demo, record the exact AI generator service, account plan, and applicable license terms here.
- **Storage Policy:** Raw `.wav` masters remain intact inside `QuizArena-Audio-Masters/`, are ignored by Git (`.gitignore`), and are excluded from Cloudflare Workers deployment bundles.

---

## 2. Processed Production Assets (`frontend/assets/audio/`)

All 10 usable masters were exported in dual compressed formats (`libopus` `.ogg` @ `64k`–`96k` primary + `libmp3lame` `.mp3` @ `96k`–`128k` fallback for Safari/iOS). Total size on disk across all 20 output files: `~1.17 MB` OGG (`1,173,496` bytes) + `~1.49 MB` MP3 (`1,526,396` bytes).

| Cue ID | Output Files | Source Master | Selected Region | Processing & Modifications | Duration | Ch | Measured Loudness | True Peak |
|---|---|---|---|---|---:|---:|---:|---:|
| `music_menu` | `menu-theme.{ogg,mp3}` | `QuizArena - Main Menu Theme.wav` (116.73s) | `61.250s – 96.159s` | Extracted 16-bar melodic loop; 400ms equal-power seam crossfade (`phase corr=0.6542`); linear normalized to `-18.0 LUFS` | `34.92s` | 2 | `-18.0 LUFS` | `-3.5 dBTP` |
| `music_battle` | `battle-theme.{ogg,mp3}` | `QuizArena - Battle Theme.wav` (179.41s) | `76.000s – 105.546s` | Extracted driving 16-bar battle loop; 400ms equal-power seam crossfade (`phase corr=0.5972`); linear normalized to `-18.0 LUFS` | `29.55s` | 2 | `-18.0 LUFS` | `-3.8 dBTP` |
| `music_win` | `victory.{ogg,mp3}` | `QuizArena - Victory Theme.wav` (60.15s) | `0.080s – 8.420s` | Isolated celebratory harp & brass fanfare before funk groove; 10ms fade-in, 550ms natural tail fade; `-15.5 LUFS` | `8.35s` | 2 | `-15.5 LUFS` | `-1.2 dBTP` |
| `music_loss` | `defeat.{ogg,mp3}` | `QuizArena - Defeat Theme.wav` (59.66s) | `0.000s – 8.850s` | Isolated complete opening harp/bell defeat motif decaying to silence before second verse; 8ms fade-in, 450ms fade-out; `-16.0 LUFS` | `8.86s` | 2 | `-16.0 LUFS` | `-3.6 dBTP` |
| `music_draw` | `draw.{ogg,mp3}` | `QuizArena - Draw Theme.wav` (64.41s) | `0.000s – 3.680s` | Isolated balanced marimba motif prior to drum groove at `3.8s`; 6ms fade-in, 320ms tail fade; `-15.5 LUFS` | `3.68s` | 2 | `-15.5 LUFS` | `-2.9 dBTP` |
| `sfx_match_found` | `match-found.{ogg,mp3}` | `QuizArena - Match Found.wav` (181.78s) | `0.920s – 2.850s` | Extracted rising sci-fi swoosh + chime hit before full beat loop; 10ms fade-in, 380ms decay fade; linear gain peak-limited | `1.94s` | 2 | `-15.1 LUFS` | `-1.0 dBTP` |
| `sfx_countdown_tick` | `countdown.{ogg,mp3}` | `QuizArena - Match Countdown.wav` (122.36s) | `1.032s – 1.165s` | Extracted crisp single countdown tick in mono for authoritative timer-driven 3–2–1 playback; 2ms attack, 25ms tail fade | `0.14s` | 1 | *impulse (<400ms)* | `-3.5 dBTP` |
| `sfx_answer_select` | `answer-select.{ogg,mp3}` | `QuizArena - Answer Selection.wav` (60.64s) | `0.000s – 0.145s` | Extracted crisp single wooden UI click in mono prior to background beat; 1.5ms attack, 30ms release fade | `0.15s` | 1 | *impulse (<400ms)* | `-4.0 dBTP` |
| `sfx_correct` | `correct-answer.{ogg,mp3}` | `QuizArena - Correct Answer.wav` (59.73s) | `0.075s – 3.250s` | Trimmed leading/trailing silence before beat at `7.8s`, preserving full ascending harp/glockenspiel tail; `-13.5 LUFS` | `3.19s` | 2 | `-13.5 LUFS` | `-5.4 dBTP` |
| `sfx_tier_promotion` | `tier-promotion.{ogg,mp3}` | `QuizArena - Tier Promotion.wav` (61.88s) | `0.850s – 4.980s` | Isolated harp glissando + celebratory brass/chime chord before dance beat at `5.1s`; 12ms fade-in, 420ms fade-out | `4.14s` | 2 | `-15.1 LUFS` | `-1.0 dBTP` |

---

## 3. Unresolved / Missing Audio Assets (Honest Reporting)

1. **`Incorrect Answer` (`sfx_wrong`) — `status: "missing"`**
   - Only 11 `.wav` files exist in `QuizArena-Audio-Masters/`; no `Incorrect Answer` master recording was supplied.
   - No substitute sound was invented. `manifest.json` keeps `sfx_wrong` marked `"status": "missing"`, and no HTTP request is made for it until an asset is provided.

2. **`Time Expired` (`sfx_time_up`) — `status: "unusable_master"`**
   - `QuizArena - Time Expired.wav` (`62.34s`, `-0.06 dBFS` peak) was inspected via 25ms onset envelopes and auditioned directly across `0–8s`, `16–32s`, `32–45s`, and `45–62s`.
   - The entire recording consists of a continuous playful finger-snap / bass / slide-whistle beat loop without an isolated buzzer or timeout cue anywhere inside it.
   - Per project rules, no arbitrary beat fragment was extracted. `manifest.json` marks `sfx_time_up` as `"status": "unusable_master"` until an isolated timeout effect is supplied.
