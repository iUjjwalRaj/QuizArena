"""Reproducible mastering script for QuizArena's original audio assets.

Reads raw masters from ``QuizArena-Audio-Masters/`` (without modifying them),
extracts phrase-accurate loops and isolated SFX/stingers, applies loudness
normalization cleanly with headroom, and exports Chromium/Firefox ``.ogg``
(Opus) + Safari ``.mp3`` assets into ``frontend/assets/audio/``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Iterable

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent.parent
MASTERS_DIR = ROOT / "QuizArena-Audio-Masters"
OUT_DIR = ROOT / "frontend" / "assets" / "audio"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

TARGET_SR = 48000


@dataclass(frozen=True)
class AssetResult:
    cue_id: str
    slug: str
    source_file: str
    kind: str
    selection_desc: str
    modifications: str
    duration_sec: float
    channels: int
    target_lufs: float
    measured_lufs: float | None
    measured_true_peak_dbtp: float | None
    ogg_path: Path
    mp3_path: Path
    ogg_bytes: int
    mp3_bytes: int


def _load_master(filename: str) -> tuple[int, np.ndarray]:
    path = MASTERS_DIR / filename
    sr, data = wavfile.read(str(path))
    if data.dtype == np.int16:
        arr = data.astype(np.float64) / 32768.0
    elif data.dtype == np.int32:
        arr = data.astype(np.float64) / 2147483648.0
    else:
        arr = data.astype(np.float64)
    if arr.ndim == 1:
        arr = arr[:, None]
    if sr != TARGET_SR:
        raise RuntimeError(f"Unexpected sample rate {sr} in {filename}")
    return sr, arr


def _find_nearest_zero_crossing(mono: np.ndarray, idx: int, search_radius: int = 240) -> int:
    lo = max(1, idx - search_radius)
    hi = min(len(mono) - 1, idx + search_radius)
    window = mono[lo : hi + 1]
    crossings = np.where((window[:-1] <= 0.0) & (window[1:] > 0.0))[0]
    if len(crossings) > 0:
        abs_positions = lo + crossings + 1
        return int(abs_positions[int(np.argmin(np.abs(abs_positions - idx)))])
    best = lo + int(np.argmin(np.abs(window)))
    return best


def _extract_segment(
    arr: np.ndarray,
    sr: int,
    start_sec: float,
    end_sec: float,
    fade_in_ms: float = 5.0,
    fade_out_ms: float = 20.0,
    mono_out: bool = False,
    align_zero: bool = True,
) -> np.ndarray:
    s_idx = max(0, int(round(start_sec * sr)))
    e_idx = min(len(arr), int(round(end_sec * sr)))
    if align_zero:
        mono = arr.mean(axis=1)
        s_idx = _find_nearest_zero_crossing(mono, s_idx, int(0.008 * sr))
        e_idx = _find_nearest_zero_crossing(mono, e_idx, int(0.008 * sr))
    seg = arr[s_idx:e_idx].copy()
    if mono_out and seg.shape[1] > 1:
        seg = seg.mean(axis=1, keepdims=True)

    fi = min(len(seg) // 2, int(round(fade_in_ms * sr / 1000.0)))
    fo = min(len(seg) // 2, int(round(fade_out_ms * sr / 1000.0)))
    if fi > 1:
        curve = np.sin(np.linspace(0.0, math.pi / 2.0, fi)) ** 2
        seg[:fi] *= curve[:, None]
    if fo > 1:
        curve = np.cos(np.linspace(0.0, math.pi / 2.0, fo)) ** 2
        seg[-fo:] *= curve[:, None]
    return seg


def _fine_align_loop_window(
    arr: np.ndarray,
    sr: int,
    approx_start_sec: float,
    approx_end_sec: float,
    search_sec: float = 0.35,
    cf_sec: float = 0.40,
) -> tuple[float, float, float]:
    """Refine loop boundary using waveform cross-correlation + spectral match around the seam."""
    mono = arr.mean(axis=1)
    cf_len = int(round(cf_sec * sr))
    half_win = int(round(search_sec * sr))
    s0 = max(cf_len, int(round(approx_start_sec * sr)))
    e0 = min(len(mono) - cf_len - half_win - 1, int(round(approx_end_sec * sr)))

    # Anchor end slightly before approx_end and slide end offset inside [-search_sec, +search_sec]
    # Comparing pre-start crossfade lead-in mono[s0 - cf_len : s0] with loop-end mono[e - cf_len : e]
    # Wait: in equal-power overlap-add:
    # We extract body [s, e], overlapping head [s, s+cf] with pre-start or tail [e-cf, e] blended into [s, s+cf]!
    # More cleanly: take body of length L = e - s; blend tail [e, e + cf] (the continuation past e!)
    # or blend [s - cf, s] (what precedes s!) over [e - cf, e].
    # That means when loop jumps from e back to s, what happened BEFORE s fades smoothly into what leads into s!
    lead_a = mono[s0 - cf_len : s0]
    norm_a = np.linalg.norm(lead_a) + 1e-9

    best_score = -1e9
    best_e = e0
    step = int(0.002 * sr)  # 2ms resolution, then refine sample-by-sample
    for e_cand in range(e0 - half_win, e0 + half_win + 1, step):
        seg_b = mono[e_cand - cf_len : e_cand]
        corr = float(np.dot(lead_a, seg_b) / (norm_a * (np.linalg.norm(seg_b) + 1e-9)))
        if corr > best_score:
            best_score = corr
            best_e = e_cand

    # Sample-level refinement (+/- 400 samples ~ 8ms) for phase lock
    fine_best = best_e
    fine_score = best_score
    for e_cand in range(max(cf_len, best_e - 400), min(len(mono) - 1, best_e + 400)):
        seg_b = mono[e_cand - cf_len : e_cand]
        corr = float(np.dot(lead_a, seg_b) / (norm_a * (np.linalg.norm(seg_b) + 1e-9)))
        if corr > fine_score:
            fine_score = corr
            fine_best = e_cand

    return s0 / sr, fine_best / sr, fine_score


def _make_seamless_loop(
    arr: np.ndarray,
    sr: int,
    start_sec: float,
    end_sec: float,
    cf_sec: float = 0.40,
) -> np.ndarray:
    """Create a sample-accurate seamless loop by crossfading the pre-start approach onto the tail."""
    s_idx = int(round(start_sec * sr))
    e_idx = int(round(end_sec * sr))
    cf_len = int(round(cf_sec * sr))
    if s_idx < cf_len:
        raise ValueError("start_sec must leave at least cf_sec before start for loop crossfade.")

    body = arr[s_idx:e_idx].copy()
    pre_start = arr[s_idx - cf_len : s_idx]

    theta = np.linspace(0.0, math.pi / 2.0, cf_len)[:, None]
    fade_out = np.cos(theta)
    fade_in = np.sin(theta)

    # Smooth equal-power transition at the end of `body` into `pre_start` (which feeds straight into `body[0]`)
    body[-cf_len:] = body[-cf_len:] * fade_out + pre_start * fade_in
    return body


def _measure_lufs(wav_path: Path) -> tuple[float | None, float | None]:
    cmd = [
        FFMPEG,
        "-hide_banner",
        "-i",
        str(wav_path),
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    stderr = res.stderr or ""
    # Parse Summary block at end of ebur128 output
    lufs_match = re.findall(r"Integrated loudness:\s*\n\s*I:\s*([-\d.]+)\s*LUFS", stderr)
    tp_match = re.findall(r"True peak:\s*\n\s*Peak:\s*([-\d.]+)\s*dBFS", stderr)
    lufs = float(lufs_match[-1]) if lufs_match else None
    tp = float(tp_match[-1]) if tp_match else None
    return lufs, tp


def _export_normalized(
    samples: np.ndarray,
    sr: int,
    cue_id: str,
    slug: str,
    source_file: str,
    kind: str,
    selection_desc: str,
    modifications: str,
    target_lufs: float,
    max_true_peak_db: float,
    opus_bitrate: str,
    mp3_bitrate: str,
) -> AssetResult:
    clipped = np.clip(samples, -1.0, 1.0)
    int16 = np.round(clipped * 32767.0).astype(np.int16)
    if int16.shape[1] == 1:
        wav_data = int16[:, 0]
        channels = 1
    else:
        wav_data = int16
        channels = int16.shape[1]

    ogg_path = OUT_DIR / f"{slug}.ogg"
    mp3_path = OUT_DIR / f"{slug}.mp3"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        raw_wav = tmp / "raw.wav"
        norm_wav = tmp / "norm.wav"
        wavfile.write(str(raw_wav), sr, wav_data)

        # Measure integrated LUFS + true peak cleanly (strictly linear gain + safe peak limiter; no heavy compression).
        measured_i, measured_tp = _measure_lufs(raw_wav)
        if measured_i is not None and measured_i > -70.0:
            gain_db = target_lufs - measured_i
        else:
            # Ultra-short impulse (< 400ms ebur128 integration window): normalize by peak with generous headroom
            pk = float(np.max(np.abs(clipped)))
            pk_db = 20.0 * math.log10(max(1e-6, pk))
            gain_db = (max_true_peak_db - 2.0) - pk_db

        # Guard true peak headroom cleanly
        if measured_tp is not None:
            max_gain = max_true_peak_db - measured_tp
            gain_db = min(gain_db, max_gain)
        else:
            pk = float(np.max(np.abs(clipped)))
            pk_db = 20.0 * math.log10(max(1e-6, pk))
            gain_db = min(gain_db, max_true_peak_db - pk_db)

        subprocess.run(
            [
                FFMPEG,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(raw_wav),
                "-af",
                f"volume={gain_db:.2f}dB,alimiter=limit={10**(max_true_peak_db/20.0):.5f}:level=false",
                "-c:a",
                "pcm_s16le",
                "-ar",
                str(sr),
                "-ac",
                str(channels),
                str(norm_wav),
            ],
            check=True,
        )

        final_i, final_tp = _measure_lufs(norm_wav)

        # Encode Opus in OGG container (gapless framing ideal for loops & Web Audio)
        subprocess.run(
            [
                FFMPEG,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(norm_wav),
                "-c:a",
                "libopus",
                "-b:a",
                opus_bitrate,
                "-vbr",
                "on",
                "-application",
                "audio",
                str(ogg_path),
            ],
            check=True,
        )

        # Encode MP3 fallback for Safari / iOS Safari compatibility
        subprocess.run(
            [
                FFMPEG,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(norm_wav),
                "-c:a",
                "libmp3lame",
                "-b:a",
                mp3_bitrate,
                str(mp3_path),
            ],
            check=True,
        )

    probe = subprocess.check_output(
        [
            FFPROBE,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(ogg_path),
        ],
        text=True,
    ).strip()
    dur = float(probe)

    return AssetResult(
        cue_id=cue_id,
        slug=slug,
        source_file=source_file,
        kind=kind,
        selection_desc=selection_desc,
        modifications=modifications,
        duration_sec=dur,
        channels=channels,
        target_lufs=target_lufs,
        measured_lufs=final_i,
        measured_true_peak_dbtp=final_tp,
        ogg_path=ogg_path,
        mp3_path=mp3_path,
        ogg_bytes=ogg_path.stat().st_size,
        mp3_bytes=mp3_path.stat().st_size,
    )


def _export_loop_seam_preview(ogg_path: Path, out_mp3: Path, tail_sec: float = 4.0) -> None:
    """Create a short preview that plays the last 4s wrapping into the first 4s of the loop."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        probe = subprocess.check_output(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(ogg_path),
            ],
            text=True,
        ).strip()
        dur = float(probe)
        tail_start = max(0.0, dur - tail_sec)
        subprocess.run(
            [
                FFMPEG,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(ogg_path),
                "-filter_complex",
                f"[0:a]atrim=start={tail_start:.4f},asetpts=PTS-STARTPTS[tail];"
                f"[0:a]atrim=0:{tail_sec:.4f},asetpts=PTS-STARTPTS[head];"
                "[tail][head]concat=n=2:v=0:a=1[out]",
                "-map",
                "[out]",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "96k",
                str(out_mp3),
            ],
            check=True,
        )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seam_dir = Path("/tmp/audio_audit")
    seam_dir.mkdir(parents=True, exist_ok=True)

    results: list[AssetResult] = []

    # 1. Main Menu Theme -> seamless ~34.9s stereo loop (-18 LUFS)
    sr, menu_arr = _load_master("QuizArena - Main Menu Theme.wav")
    m_s, m_e, m_corr = _fine_align_loop_window(menu_arr, sr, 61.25, 96.15, search_sec=0.35, cf_sec=0.40)
    menu_loop = _make_seamless_loop(menu_arr, sr, m_s, m_e, cf_sec=0.40)
    results.append(
        _export_normalized(
            menu_loop,
            sr,
            cue_id="music_menu",
            slug="menu-theme",
            source_file="QuizArena - Main Menu Theme.wav",
            kind="music",
            selection_desc=f"{m_s:.3f}s -> {m_e:.3f}s (phase corr={m_corr:.4f})",
            modifications="Extracted main 16-bar melodic phrase; 400ms equal-power seam crossfade; linear normalized to -18 LUFS.",
            target_lufs=-18.0,
            max_true_peak_db=-1.5,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 2. Battle Theme -> seamless ~29.5s stereo 16-bar loop (-18 LUFS)
    sr, battle_arr = _load_master("QuizArena - Battle Theme.wav")
    b_s, b_e, b_corr = _fine_align_loop_window(battle_arr, sr, 76.00, 105.55, search_sec=0.25, cf_sec=0.40)
    battle_loop = _make_seamless_loop(battle_arr, sr, b_s, b_e, cf_sec=0.40)
    results.append(
        _export_normalized(
            battle_loop,
            sr,
            cue_id="music_battle",
            slug="battle-theme",
            source_file="QuizArena - Battle Theme.wav",
            kind="music",
            selection_desc=f"{b_s:.3f}s -> {b_e:.3f}s (phase corr={b_corr:.4f})",
            modifications="Extracted driving 16-bar battle phrase; 400ms equal-power seam crossfade; linear normalized to -18 LUFS.",
            target_lufs=-18.0,
            max_true_peak_db=-1.5,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 3. Victory Theme -> self-contained opening orchestral fanfare before 8.8s funk groove
    sr, vic_arr = _load_master("QuizArena - Victory Theme.wav")
    vic_seg = _extract_segment(vic_arr, sr, 0.08, 8.42, fade_in_ms=10.0, fade_out_ms=550.0, mono_out=False)
    results.append(
        _export_normalized(
            vic_seg,
            sr,
            cue_id="music_win",
            slug="victory",
            source_file="QuizArena - Victory Theme.wav",
            kind="music",
            selection_desc="0.080s -> 8.420s",
            modifications="Isolated opening celebratory harp & brass fanfare cleanly before funk groove enters; 10ms fade-in, 550ms natural tail fade; -15.5 LUFS.",
            target_lufs=-15.5,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 4. Defeat Theme -> self-contained opening harp/bell cadence ending naturally at 8.85s
    sr, def_arr = _load_master("QuizArena - Defeat Theme.wav")
    def_seg = _extract_segment(def_arr, sr, 0.00, 8.85, fade_in_ms=8.0, fade_out_ms=450.0, mono_out=False)
    results.append(
        _export_normalized(
            def_seg,
            sr,
            cue_id="music_loss",
            slug="defeat",
            source_file="QuizArena - Defeat Theme.wav",
            kind="music",
            selection_desc="0.000s -> 8.850s",
            modifications="Isolated complete opening defeat motif decaying before second section at 9.0s; 8ms fade-in, 450ms fade-out; -16.0 LUFS.",
            target_lufs=-16.0,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 5. Draw Theme -> clean neutral marimba motif (0.00s -> 3.68s) before drums enter at 3.8s
    sr, draw_arr = _load_master("QuizArena - Draw Theme.wav")
    draw_seg = _extract_segment(draw_arr, sr, 0.00, 3.68, fade_in_ms=6.0, fade_out_ms=320.0, mono_out=False)
    results.append(
        _export_normalized(
            draw_seg,
            sr,
            cue_id="music_draw",
            slug="draw",
            source_file="QuizArena - Draw Theme.wav",
            kind="music",
            selection_desc="0.000s -> 3.680s",
            modifications="Isolated opening balanced marimba motif prior to groove drop at 3.8s; 6ms fade-in, 320ms tail fade; -15.5 LUFS.",
            target_lufs=-15.5,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 6. Match Found -> isolated whoosh + rising brass/chime confirmation (0.92s -> 2.85s)
    sr, mf_arr = _load_master("QuizArena - Match Found.wav")
    mf_seg = _extract_segment(mf_arr, sr, 0.92, 2.85, fade_in_ms=10.0, fade_out_ms=380.0, mono_out=False)
    results.append(
        _export_normalized(
            mf_seg,
            sr,
            cue_id="sfx_match_found",
            slug="match-found",
            source_file="QuizArena - Match Found.wav",
            kind="sfx",
            selection_desc="0.920s -> 2.850s",
            modifications="Extracted initial sci-fi swoosh and chime confirmation before beat loop; 10ms fade-in, 380ms decay fade; -13.5 LUFS.",
            target_lufs=-13.5,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 7. Match Countdown -> crisp single tick (1.032s -> 1.165s) triggered on 3, 2, 1 (mono)
    sr, cd_arr = _load_master("QuizArena - Match Countdown.wav")
    cd_seg = _extract_segment(cd_arr, sr, 1.032, 1.165, fade_in_ms=2.0, fade_out_ms=25.0, mono_out=True)
    results.append(
        _export_normalized(
            cd_seg,
            sr,
            cue_id="sfx_countdown_tick",
            slug="countdown",
            source_file="QuizArena - Match Countdown.wav",
            kind="sfx",
            selection_desc="1.032s -> 1.165s",
            modifications="Extracted isolated percussive countdown tick in mono for exact 3-2-1 timer triggers; 2ms attack, 25ms tail fade; -13.5 LUFS.",
            target_lufs=-13.5,
            max_true_peak_db=-1.5,
            opus_bitrate="64k",
            mp3_bitrate="96k",
        )
    )

    # 8. Answer Selection -> crisp single UI click (0.000s -> 0.145s, mono)
    sr, ans_arr = _load_master("QuizArena - Answer Selection.wav")
    ans_seg = _extract_segment(ans_arr, sr, 0.000, 0.145, fade_in_ms=1.5, fade_out_ms=30.0, mono_out=True)
    results.append(
        _export_normalized(
            ans_seg,
            sr,
            cue_id="sfx_answer_select",
            slug="answer-select",
            source_file="QuizArena - Answer Selection.wav",
            kind="sfx",
            selection_desc="0.000s -> 0.145s",
            modifications="Extracted isolated subtle UI wood-tap click in mono; 1.5ms fade-in, 30ms release fade; -14.0 LUFS.",
            target_lufs=-14.0,
            max_true_peak_db=-2.0,
            opus_bitrate="64k",
            mp3_bitrate="96k",
        )
    )

    # 9. Correct Answer -> complete ascending harp/glockenspiel chime (0.075s -> 3.25s)
    sr, corr_arr = _load_master("QuizArena - Correct Answer.wav")
    corr_seg = _extract_segment(corr_arr, sr, 0.075, 3.250, fade_in_ms=5.0, fade_out_ms=280.0, mono_out=False)
    results.append(
        _export_normalized(
            corr_seg,
            sr,
            cue_id="sfx_correct",
            slug="correct-answer",
            source_file="QuizArena - Correct Answer.wav",
            kind="sfx",
            selection_desc="0.075s -> 3.250s",
            modifications="Trimmed silence after natural harp/chime sparkle before background loop at 7.8s; 5ms fade-in, 280ms release fade; -13.5 LUFS.",
            target_lufs=-13.5,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # 10. Tier Promotion -> opening glissando + celebratory chord fanfare (0.85s -> 4.98s)
    sr, tp_arr = _load_master("QuizArena - Tier Promotion.wav")
    tp_seg = _extract_segment(tp_arr, sr, 0.850, 4.980, fade_in_ms=12.0, fade_out_ms=420.0, mono_out=False)
    results.append(
        _export_normalized(
            tp_seg,
            sr,
            cue_id="sfx_tier_promotion",
            slug="tier-promotion",
            source_file="QuizArena - Tier Promotion.wav",
            kind="sfx",
            selection_desc="0.850s -> 4.980s",
            modifications="Isolated celebratory ascending harp/brass tier-up fanfare prior to dance beat at 5.1s; 12ms fade-in, 420ms fade-out; -13.5 LUFS.",
            target_lufs=-13.5,
            max_true_peak_db=-1.0,
            opus_bitrate="96k",
            mp3_bitrate="128k",
        )
    )

    # Export loop seam checks for auditioning
    _export_loop_seam_preview(OUT_DIR / "menu-theme.ogg", seam_dir / "menu_seam.mp3")
    _export_loop_seam_preview(OUT_DIR / "battle-theme.ogg", seam_dir / "battle_seam.mp3")

    summary = []
    for r in results:
        print(
            f"{r.cue_id:20s} -> {r.slug}.{{ogg,mp3}} | dur={r.duration_sec:5.2f}s | ch={r.channels} "
            f"| ogg={r.ogg_bytes/1024:6.1f}KB mp3={r.mp3_bytes/1024:6.1f}KB "
            f"| LUFS={r.measured_lufs} dBTP={r.measured_true_peak_dbtp} | sel={r.selection_desc}"
        )
        summary.append(
            {
                "cue_id": r.cue_id,
                "slug": r.slug,
                "source_file": r.source_file,
                "kind": r.kind,
                "selection": r.selection_desc,
                "modifications": r.modifications,
                "duration_sec": round(r.duration_sec, 3),
                "channels": r.channels,
                "target_lufs": r.target_lufs,
                "measured_lufs": r.measured_lufs,
                "measured_true_peak_dbtp": r.measured_true_peak_dbtp,
                "ogg_bytes": r.ogg_bytes,
                "mp3_bytes": r.mp3_bytes,
            }
        )

    (seam_dir / "processed_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
