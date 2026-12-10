"""Playwright integration tests for AudioManager lifecycle, decoding, deduplication, and error handling.

Uses temporary in-memory PCM WAV bytes intercepted ONLY in Playwright routes so
test audio stays completely isolated from `frontend/assets/audio/`.
This tests the Web Audio integration pipeline — NOT authentic QuizUp 2.0 sounds.
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import time
import urllib.request
import wave

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TEST_DB = ROOT / "tmp" / "audio_lifecycle.sqlite3"
BASE_URL = "http://127.0.0.1:5056"


def wait_for_health(server_proc, timeout_s: float = 90.0) -> None:
    deadline = time.time() + timeout_s
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.time() < deadline:
        if server_proc.poll() is not None:
            raise RuntimeError("Server exited early")
        try:
            with opener.open(f"{BASE_URL}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("Server health timed out")


def make_silent_wav_bytes(duration_ms: int = 180, freq_hz: float = 440.0) -> bytes:
    """Generate a tiny valid PCM WAV buffer purely for Web Audio decoding tests."""
    sample_rate = 22050
    num_samples = int(sample_rate * duration_ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            val = int(1600 * math.sin(2 * math.pi * freq_hz * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def run_audio_tests() -> None:
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{TEST_DB}{suffix}")
        if p.exists():
            p.unlink()

    server = subprocess.Popen(
        [
            sys.executable,
            "-u",
            str(ROOT / "run.py"),
            "--host",
            "127.0.0.1",
            "--port",
            "5056",
            "--db",
            str(TEST_DB),
        ],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )

    test_wav = make_silent_wav_bytes(220, 440.0)
    real_manifest = json.loads(
        (ROOT / "frontend" / "assets" / "audio" / "manifest.json").read_text(encoding="utf-8")
    )

    try:
        wait_for_health(server)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            ctx_a = browser.new_context(viewport={"width": 390, "height": 844})
            ctx_b = browser.new_context(viewport={"width": 390, "height": 844})

            # Intercept manifest & audio on ctx_a ONLY to test real decode, playback, and 404 failure.
            def route_manifest(route):
                patched = json.loads(json.dumps(real_manifest))
                for cue in patched["cues"]:
                    if cue["id"] in (
                        "music_battle",
                        "music_win",
                        "music_loss",
                        "music_draw",
                        "sfx_answer_lock",
                        "sfx_correct",
                        "sfx_wrong",
                        "sfx_ui_tap",
                    ):
                        cue["status"] = "test_stub"
                    elif cue["id"] == "sfx_countdown_tick":
                        # Deliberately point to a 404 to test failure resilience.
                        cue["status"] = "test_broken"
                        cue["path"] = "/assets/audio/nonexistent_test_404.wav"
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(patched),
                )

            def route_audio(route):
                if "nonexistent_test_404.wav" in route.request.url:
                    route.fulfill(status=404, body="Not found")
                else:
                    route.fulfill(
                        status=200,
                        content_type="audio/wav",
                        body=test_wav,
                    )

            ctx_a.route("**/assets/audio/manifest.json", route_manifest)
            ctx_a.route("**/assets/audio/*.ogg", route_audio)
            ctx_a.route("**/assets/audio/*.wav", route_audio)

            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()
            page_a.set_default_timeout(60000)
            page_b.set_default_timeout(60000)

            # Setup guests
            page_a.goto(BASE_URL)
            page_a.fill("#setup-nickname", "AudioA")
            page_a.click("#setup-submit")
            page_a.wait_for_selector("text=Pick a topic")

            page_b.goto(BASE_URL)
            page_b.fill("#setup-nickname", "AudioB")
            page_b.click("#setup-submit")
            page_b.wait_for_selector("text=Pick a topic")

            # Wait briefly for async decode of all 8 test WAV stubs + 1 404 cue
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 8"
            )
            diag0 = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag0["unlocked"] is True
            assert diag0["assetCounts"]["loaded"] == 8, diag0
            assert diag0["assetCounts"]["failed"] == 1, diag0  # sfx_countdown_tick 404 handled cleanly

            # Start 2-player random match in Geography
            page_a.click('[data-topic-id="geography"]')
            page_a.click("#btn-play-random")
            page_b.click('[data-topic-id="geography"]')
            page_b.click("#btn-play-random")

            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=10000)

            # Wait across multiple 750ms polls
            page_a.wait_for_timeout(1600)
            diag_match = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_match["activeLoop"]["cueId"] == "music_battle", diag_match
            battle_starts = [
                e for e in diag_match["triggeredLog"] if e["cueId"] == "music_battle" and e["playedAudio"]
            ]
            assert len(battle_starts) == 1, f"Polling restarted music_battle: {battle_starts}"

            # Test mute -> stops loop; unmute -> resumes loop!
            page_a.click("#duel-mute-btn")
            diag_muted = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_muted["prefs"]["muted"] is True
            assert diag_muted["activeLoop"] is None, "Muting did not stop active loop"
            assert diag_muted["desiredLoop"]["cueId"] == "music_battle"

            page_a.click("#duel-mute-btn")
            diag_unmuted = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_unmuted["prefs"]["muted"] is False
            assert diag_unmuted["activeLoop"]["cueId"] == "music_battle", "Unmuting did not resume music_battle"

            # Test disabling musicEnabled -> stops loop; re-enabling -> resumes loop!
            page_a.evaluate("() => window.__quizArenaAudio.updatePrefs({ musicEnabled: false })")
            assert page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop") is None
            page_a.evaluate("() => window.__quizArenaAudio.updatePrefs({ musicEnabled: true })")
            assert page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop.cueId") == "music_battle"

            # Test hidden tab suppresses SFX (no backlog on return)
            page_a.evaluate("""() => {
                Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
                window.__quizArenaAudio.playSfx('sfx_correct', 'hidden_test_key');
            }""")
            hidden_entries = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.eventKey === 'hidden_test_key')"
            )
            assert len(hidden_entries) == 1 and hidden_entries[0]["playedAudio"] is False
            # Restore visibilityState and verify same key does not replay as backlog
            page_a.evaluate("""() => {
                Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
                window.__quizArenaAudio.playSfx('sfx_correct', 'hidden_test_key');
            }""")
            after_visible = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.eventKey === 'hidden_test_key')"
            )
            assert len(after_visible) == 1, "Backgrounded SFX replayed upon returning!"

            # Test reload during active match + user tap restores music_battle!
            page_a.reload()
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 8"
            )
            # Click inside viewport to unlock AudioContext after reload
            page_a.click(".duel-question-prompt")
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId === 'music_battle'",
                timeout=5000,
            )

            # Answer round 1 -> verify sfx_answer_lock plays once (not duplicated by retry/poll)
            page_a.click('[data-opt-index="0"]')
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.some(e => e.cueId === 'sfx_answer_lock' && e.playedAudio === true)"
            )
            page_b.click('[data-opt-index="1"]')
            page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=6000)
            # Reveal SFX played exactly once for round 1
            rev_logs = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.eventKey && e.eventKey.endsWith(':r1:reveal'))"
            )
            assert len(rev_logs) == 1 and rev_logs[0]["playedAudio"] is True, rev_logs

            # Leave match -> navigating away stops looping music and starts terminal result music once
            page_a.click("#duel-leave-btn")
            page_a.click("[data-modal-confirm]")
            page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=8000)
            diag_res = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_res["activeLoop"] is None, f"Looping music did not stop on Results: {diag_res}"
            assert diag_res["desiredLoop"] is None
            res_music = [
                e for e in diag_res["triggeredLog"] if e["kind"] == "music_stinger" and e["playedAudio"]
            ]
            assert len(res_music) == 1 and res_music[0]["cueId"] == "music_loss", diag_res["triggeredLog"]

            # Navigate back to Topics -> stops result stinger cleanly
            page_a.click("#results-exit-topics")
            page_a.wait_for_selector("text=Pick a topic")
            diag_exit = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_exit["activeLoop"] is None
            assert diag_exit["activeOneShotMusic"] is None

            print("ALL AUDIO LIFECYCLE INTEGRATION TESTS PASSED!")
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    run_audio_tests()
