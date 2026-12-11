#!/usr/bin/env python3
"""Synthesize original, non-harsh Incorrect Answer and Time Expired cues for QuizArena.

Outputs ONLY the two previously missing/unusable SFX cues in OGG (Opus) and MP3:
  - frontend/assets/audio/incorrect-answer.{ogg,mp3}  (sfx_wrong, ~0.68s)
  - frontend/assets/audio/time-expired.{ogg,mp3}      (sfx_time_up, ~0.85s)

Leaves the existing 10 audio assets untouched.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "frontend" / "assets" / "audio"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

SR = 48000
TARGET_LUFS = -14.8
MAX_TRUE_PEAK_DBTP = -1.8


def lowpass_stereo(sig: np.ndarray, cutoff_hz: float, order: int = 4) -> np.ndarray:
    b, a = butter(order, cutoff_hz / (SR * 0.5), btype="low")
    out = np.empty_like(sig)
    out[:, 0] = filtfilt(b, a, sig[:, 0])
    out[:, 1] = filtfilt(b, a, sig[:, 1])
    return out


def bandpass_mono(sig: np.ndarray, lo_hz: float, hi_hz: float, order: int = 2) -> np.ndarray:
    b, a = butter(order, [lo_hz / (SR * 0.5), hi_hz / (SR * 0.5)], btype="band")
    return filtfilt(b, a, sig)


def add_room_reflections(sig: np.ndarray, wet: float = 0.16) -> np.ndarray:
    """Subtle damped early-reflection ambience matching studio chime tails."""
    n = len(sig)
    wet_buf = np.zeros_like(sig)
    taps = [
        (int(0.013 * SR), 0.45, 0.25),
        (int(0.027 * SR), 0.22, 0.42),
        (int(0.043 * SR), 0.30, 0.18),
        (int(0.064 * SR), 0.14, 0.22),
    ]
    for delay, gl, gr in taps:
        if delay >= n:
            continue
        wet_buf[delay:, 0] += sig[: n - delay, 0] * gl + sig[: n - delay, 1] * (gr * 0.35)
        wet_buf[delay:, 1] += sig[: n - delay, 1] * gr + sig[: n - delay, 0] * (gl * 0.35)
    wet_buf = lowpass_stereo(wet_buf, 1450.0, order=2)
    return sig + wet * wet_buf


def synth_mallet_note(
    total_len: int,
    start_s: float,
    dur_s: float,
    f0: float,
    f1: float | None,
    glide_start_frac: float,
    glide_end_frac: float,
    harmonics: list[tuple[float, float, float]],
    knock_center_hz: float,
    knock_amt: float,
    pan: float,
    attack_s: float = 0.008,
    release_s: float = 0.045,
) -> np.ndarray:
    """Render one warm electronic-mallet note with per-partial damping into stereo buffer."""
    out = np.zeros((total_len, 2), dtype=np.float64)
    i0 = int(round(start_s * SR))
    n = int(round(dur_s * SR))
    if i0 >= total_len or n <= 0:
        return out
    n = min(n, total_len - i0)
    t = np.arange(n, dtype=np.float64) / SR
    u = t / dur_s

    # Smooth frequency trajectory: gentle initial settle (+10 cents over 25ms) + optional drop
    freq_env = np.full(n, float(f0), dtype=np.float64)
    if f0 > 0:
        settle = 1.0 + 0.006 * np.exp(-t / 0.020)
        freq_env *= settle
    if f1 is not None and f1 != f0:
        # Smooth cubic ease between glide_start_frac and glide_end_frac
        g = np.clip((u - glide_start_frac) / max(1e-6, glide_end_frac - glide_start_frac), 0.0, 1.0)
        smooth_g = 3.0 * g**2 - 2.0 * g**3
        freq_env = freq_env * ((1.0 - smooth_g) + smooth_g * (f1 / f0))

    # Gentle stereo micro-detune (±0.18%) for wide modern chime feel
    phase_l = 2.0 * np.pi * np.cumsum(freq_env * 0.9982) / SR
    phase_r = 2.0 * np.pi * np.cumsum(freq_env * 1.0018) / SR

    # Overall amplitude envelope: smooth attack + release
    env = np.ones(n, dtype=np.float64)
    att_n = max(1, int(round(attack_s * SR)))
    rel_n = max(1, int(round(release_s * SR)))
    if att_n < n:
        env[:att_n] = np.sin(0.5 * np.pi * np.linspace(0.0, 1.0, att_n))
    if rel_n < n:
        env[-rel_n:] *= np.cos(0.5 * np.pi * np.linspace(0.0, 1.0, rel_n)) ** 1.4

    sig_l = np.zeros(n, dtype=np.float64)
    sig_r = np.zeros(n, dtype=np.float64)
    for mult, weight, damp in harmonics:
        partial_env = np.exp(-damp * t)
        sig_l += weight * partial_env * np.sin(mult * phase_l)
        sig_r += weight * partial_env * np.sin(mult * phase_r)

    # Subtle filtered wooden/electronic knock transient (never raw white noise)
    if knock_amt > 0:
        rng = np.random.default_rng(int(f0 * 100))
        noise = rng.standard_normal(n) * np.exp(-t / 0.0045)
        knock = bandpass_mono(noise, max(120.0, knock_center_hz * 0.65), min(3200.0, knock_center_hz * 1.45), order=2)
        pk = np.max(np.abs(knock)) + 1e-12
        knock = (knock / pk) * knock_amt
        sig_l += knock
        sig_r += knock

    gain_l = np.cos(0.5 * np.pi * np.clip(pan, 0.0, 1.0))
    gain_r = np.sin(0.5 * np.pi * np.clip(pan, 0.0, 1.0))
    out[i0 : i0 + n, 0] = sig_l * env * gain_l
    out[i0 : i0 + n, 1] = sig_r * env * gain_r
    return out


def build_incorrect_answer() -> np.ndarray:
    """Warm, playful descending two-note electronic drop (~0.70s): F4 -> C4(playful drop)."""
    dur_s = 0.70
    total_len = int(round(dur_s * SR))
    # Harmonically warm electronic marimba/Rhodes voice cohesive with correct-answer & defeat
    harmonics_1 = [
        (1.0, 1.00, 5.4),
        (2.0, 0.38, 8.8),
        (3.0, 0.15, 14.5),
        (4.0, 0.05, 22.0),
    ]
    harmonics_2 = [
        (1.0, 1.00, 4.3),
        (2.0, 0.34, 7.8),
        (3.0, 0.11, 13.0),
        (0.5, 0.10, 5.2),
    ]
    n1 = synth_mallet_note(
        total_len=total_len,
        start_s=0.000,
        dur_s=0.25,
        f0=349.23,  # F4
        f1=339.0,
        glide_start_frac=0.40,
        glide_end_frac=1.0,
        harmonics=harmonics_1,
        knock_center_hz=920.0,
        knock_amt=0.14,
        pan=0.40,
        attack_s=0.005,
        release_s=0.070,
    )
    n2 = synth_mallet_note(
        total_len=total_len,
        start_s=0.155,
        dur_s=0.535,
        f0=261.63,  # C4 (descending 4th below F4)
        f1=243.50,  # playful gentle downward pitch drop (~1.25 semitones)
        glide_start_frac=0.12,
        glide_end_frac=0.80,
        harmonics=harmonics_2,
        knock_center_hz=700.0,
        knock_amt=0.11,
        pan=0.60,
        attack_s=0.006,
        release_s=0.095,
    )
    mix = n1 + n2
    mix = add_room_reflections(mix, wet=0.16)
    mix = lowpass_stereo(mix, 2600.0, order=3)
    # Clean global head/tail fade so zero clicks
    fade_in = int(0.003 * SR)
    fade_out = int(0.055 * SR)
    mix[:fade_in] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    mix[-fade_out:] *= (np.cos(0.5 * np.pi * np.linspace(0.0, 1.0, fade_out)) ** 1.5)[:, None]
    return mix


def build_time_expired() -> np.ndarray:
    """Distinctive clean urgent electronic timeout signal (~0.86s) with downward pitch settle."""
    dur_s = 0.86
    total_len = int(round(dur_s * SR))
    pulse_harm = [
        (1.0, 1.00, 14.5),
        (1.5, 0.34, 17.0),  # urgent clean 5th harmonic ping
        (2.0, 0.28, 19.0),
        (2.5, 0.10, 24.0),
    ]
    tail_harm = [
        (1.0, 1.00, 4.4),
        (1.5, 0.24, 9.0),
        (2.0, 0.28, 9.8),
        (0.5, 0.14, 5.2),
    ]
    p1 = synth_mallet_note(
        total_len=total_len,
        start_s=0.000,
        dur_s=0.115,
        f0=523.25,  # C5 crisp urgent ping
        f1=508.00,
        glide_start_frac=0.35,
        glide_end_frac=1.0,
        harmonics=pulse_harm,
        knock_center_hz=1750.0,
        knock_amt=0.15,
        pan=0.40,
        attack_s=0.003,
        release_s=0.032,
    )
    p2 = synth_mallet_note(
        total_len=total_len,
        start_s=0.125,
        dur_s=0.115,
        f0=466.16,  # Bb4 stepping down
        f1=450.00,
        glide_start_frac=0.35,
        glide_end_frac=1.0,
        harmonics=pulse_harm,
        knock_center_hz=1600.0,
        knock_amt=0.14,
        pan=0.60,
        attack_s=0.003,
        release_s=0.032,
    )
    p3 = synth_mallet_note(
        total_len=total_len,
        start_s=0.250,
        dur_s=0.600,
        f0=440.00,  # A4
        f1=293.66,  # smooth downward electronic power-down glide (A4 -> D4)
        glide_start_frac=0.08,
        glide_end_frac=0.80,
        harmonics=tail_harm,
        knock_center_hz=1350.0,
        knock_amt=0.12,
        pan=0.50,
        attack_s=0.004,
        release_s=0.110,
    )
    mix = p1 + p2 + p3
    mix = add_room_reflections(mix, wet=0.16)
    mix = lowpass_stereo(mix, 2650.0, order=3)
    fade_in = int(0.003 * SR)
    fade_out = int(0.075 * SR)
    mix[:fade_in] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    mix[-fade_out:] *= (np.cos(0.5 * np.pi * np.linspace(0.0, 1.0, fade_out)) ** 1.5)[:, None]
    return mix


def measure_lufs_and_peak(wav_path: Path) -> tuple[float, float]:
    res = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-nostats", "-i", str(wav_path),
            "-af", "ebur128=peak=true", "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )
    log = res.stderr
    lufs_matches = re.findall(r"I:\s*(-?[0-9.]+)\s+LUFS", log)
    peak_matches = re.findall(r"Peak:\s*(-?[0-9.]+)\s+dBFS", log)
    if not lufs_matches or not peak_matches:
        raise RuntimeError(f"Could not parse ebur128 output for {wav_path}:\n{log[-400:]}")
    return float(lufs_matches[-1]), float(peak_matches[-1])


def ffprobe_duration(path: Path) -> float:
    res = subprocess.run(
        [
            FFPROBE, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return round(float(res.stdout.strip()), 3)


def normalize_and_export(samples: np.ndarray, stem: str) -> dict:
    # Initial peak safety at -3 dBFS before measuring LUFS
    peak = float(np.max(np.abs(samples)) + 1e-12)
    sig = samples * (0.7079 / peak)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        raw_wav = tmp / f"{stem}_raw.wav"
        wavfile.write(raw_wav, SR, np.clip(sig * 32767.0, -32767.0, 32767.0).astype(np.int16))
        lufs_0, tp_0 = measure_lufs_and_peak(raw_wav)

        # Compute linear scaling toward TARGET_LUFS clamped by MAX_TRUE_PEAK_DBTP
        gain_db = min(TARGET_LUFS - lufs_0, MAX_TRUE_PEAK_DBTP - tp_0)
        lin_gain = 10.0 ** (gain_db / 20.0)
        master_sig = sig * lin_gain

        # Transparent soft peak protection if transient approaches ceiling
        ceiling_lin = 10.0 ** (MAX_TRUE_PEAK_DBTP / 20.0)
        max_abs = float(np.max(np.abs(master_sig)))
        if max_abs > ceiling_lin:
            master_sig = np.tanh(master_sig / ceiling_lin) * ceiling_lin

        master_wav = tmp / f"{stem}_master.wav"
        wavfile.write(master_wav, SR, np.clip(master_sig * 32767.0, -32767.0, 32767.0).astype(np.int16))
        lufs_final, tp_final = measure_lufs_and_peak(master_wav)

        ogg_out = OUT_DIR / f"{stem}.ogg"
        mp3_out = OUT_DIR / f"{stem}.mp3"

        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error", "-i", str(master_wav),
                "-c:a", "libopus", "-b:a", "96k", "-ar", str(SR), "-ac", "2",
                str(ogg_out),
            ],
            check=True,
        )
        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error", "-i", str(master_wav),
                "-c:a", "libmp3lame", "-b:a", "128k", "-ar", str(SR), "-ac", "2",
                str(mp3_out),
            ],
            check=True,
        )

        ogg_dur = ffprobe_duration(ogg_out)
        mp3_dur = ffprobe_duration(mp3_out)
        ogg_lufs, ogg_tp = measure_lufs_and_peak(ogg_out)
        return {
            "stem": stem,
            "ogg_bytes": os.path.getsize(ogg_out),
            "mp3_bytes": os.path.getsize(mp3_out),
            "ogg_duration_sec": ogg_dur,
            "mp3_duration_sec": mp3_dur,
            "lufs": ogg_lufs,
            "true_peak_dbtp": ogg_tp,
            "wav_lufs": lufs_final,
            "wav_peak_dbfs": tp_final,
        }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    res_wrong = normalize_and_export(build_incorrect_answer(), "incorrect-answer")
    res_timeout = normalize_and_export(build_time_expired(), "time-expired")
    for info in (res_wrong, res_timeout):
        print(
            f"{info['stem']}: dur={info['ogg_duration_sec']:.3f}s (mp3 {info['mp3_duration_sec']:.3f}s), "
            f"lufs={info['lufs']:.1f} LUFS, peak={info['true_peak_dbtp']:.1f} dBTP, "
            f"ogg={info['ogg_bytes']}B, mp3={info['mp3_bytes']}B"
        )


if __name__ == "__main__":
    main()
