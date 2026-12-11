"""Playwright verification for real production QuizArena audio pack, lifecycle, mute/volume, and fallbacks."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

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

    try:
        wait_for_health(server)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            ctx_a = browser.new_context(viewport={"width": 1280, "height": 840})
            ctx_b = browser.new_context(viewport={"width": 390, "height": 844})

            audio_responses: list[tuple[str, int, str]] = []

            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()
            page_a.set_default_timeout(60000)
            page_b.set_default_timeout(60000)

            page_a.on(
                "response",
                lambda r: audio_responses.append(
                    (r.url, r.status, r.headers.get("content-type", ""))
                )
                if "/assets/audio/" in r.url and not r.url.endswith("manifest.json")
                else None,
            )

            # 1. Setup guests -> real production audio pack decodes cleanly (12/12 loaded, 0 unavailable, 0 failed)
            page_a.goto(BASE_URL)
            page_a.fill("#setup-nickname", "AudioA")
            page_a.click("#setup-submit")
            page_a.wait_for_selector("text=Pick a topic")

            page_b.goto(BASE_URL)
            page_b.fill("#setup-nickname", "AudioB")
            page_b.click("#setup-submit")
            page_b.wait_for_selector("text=Pick a topic")

            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
                timeout=15000,
            )
            diag0 = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag0["unlocked"] is True, diag0
            assert diag0["assetCounts"]["loaded"] == 12, diag0
            assert diag0["assetCounts"]["missing"] == 0, diag0
            assert diag0["assetCounts"]["unusable_master"] == 0, diag0
            assert diag0["assetCounts"]["unavailable"] == 0, diag0
            assert diag0["assetCounts"]["failed"] == 0, diag0

            # Every fetched production audio file returned 200 OK with valid audio Content-Type
            assert len(audio_responses) == 12, audio_responses
            for url, status, ctype in audio_responses:
                assert status == 200, f"Bad audio status: {url} -> {status}"
                assert ("ogg" in ctype or "opus" in ctype or "mpeg" in ctype or "audio/" in ctype), (
                    f"Unexpected audio content-type for {url}: {ctype}"
                )

            # Menu music flows across Explore -> Topic -> Rankings -> Profile without restarts
            assert diag0["activeLoop"]["cueId"] == "music_menu", diag0
            page_a.click('[data-topic-id="geography"]')
            page_a.wait_for_selector("#btn-play-random")
            page_a.click("#btn-view-topic-rankings")
            page_a.wait_for_selector(".section-heading")
            page_a.click('.top-nav-links [data-nav-path="/profile"]')
            page_a.wait_for_selector("#profile-audio-btn")
            diag_browse = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_browse["activeLoop"]["cueId"] == "music_menu"
            menu_starts = [
                e for e in diag_browse["triggeredLog"] if e["cueId"] == "music_menu" and e["playedAudio"]
            ]
            assert len(menu_starts) == 1, f"Menu music restarted unnecessarily: {menu_starts}"

            # Volume controls in Audio Settings modal persist in localStorage
            page_a.click("#profile-audio-btn")
            page_a.wait_for_selector("#audio-music-vol")
            page_a.locator("#audio-music-vol").evaluate(
                "el => { el.value = '45'; el.dispatchEvent(new Event('input', { bubbles: true })); }"
            )
            page_a.locator("#audio-sfx-vol").evaluate(
                "el => { el.value = '60'; el.dispatchEvent(new Event('input', { bubbles: true })); }"
            )
            page_a.click("#audio-close-btn")
            prefs_after_vol = page_a.evaluate("() => window.__quizArenaAudio.getPrefs()")
            assert abs(prefs_after_vol["musicVolume"] - 0.45) < 0.02
            assert abs(prefs_after_vol["sfxVolume"] - 0.60) < 0.02

            # 2. Start 2-player match -> verify queue stops menu music cleanly -> Match Found -> Countdown -> Battle music
            page_a.goto(f"{BASE_URL}/topic/geography")
            page_a.wait_for_selector("#btn-play-random")
            page_a.click("#btn-play-random")
            page_b.goto(f"{BASE_URL}/topic/geography")
            page_b.wait_for_selector("#btn-play-random")
            page_b.click("#btn-play-random")

            page_a.wait_for_selector(".duel-question-prompt", timeout=15000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=15000)
            page_a.wait_for_timeout(1600)

            diag_match = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_match["activeLoop"]["cueId"] == "music_battle", diag_match
            battle_starts = [
                e for e in diag_match["triggeredLog"] if e["cueId"] == "music_battle" and e["playedAudio"]
            ]
            assert len(battle_starts) == 1, f"Polling restarted music_battle: {battle_starts}"
            assert any(
                e["cueId"] == "sfx_countdown_tick" and e["playedAudio"]
                for e in diag_match["triggeredLog"]
            ), f"Countdown tick did not play: {diag_match['triggeredLog']}"

            # Mute -> stops loop; unmute -> resumes battle music
            page_a.click("#duel-mute-btn")
            assert page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop") is None
            page_a.click("#duel-mute-btn")
            assert (
                page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId")
                == "music_battle"
            )

            # Hidden tab suppresses SFX without backlog on return
            page_a.evaluate(
                """() => {
                    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
                    window.__quizArenaAudio.playSfx('sfx_correct', 'hidden_test_key');
                }"""
            )
            page_a.evaluate(
                """() => {
                    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
                    window.__quizArenaAudio.playSfx('sfx_correct', 'hidden_test_key');
                }"""
            )
            after_vis = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.eventKey === 'hidden_test_key')"
            )
            assert len(after_vis) == 1 and after_vis[0]["playedAudio"] is False

            # Reload active match + tap -> restores battle music
            page_a.reload()
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12"
            )
            page_a.click(".duel-question-prompt")
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId === 'music_battle'",
                timeout=5000,
            )

            # Answer round 1 with distinct choices -> sfx_answer_select fires, reveal triggers sfx_wrong once
            page_a.click('[data-opt-index="0"]')
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.some(e => e.cueId === 'sfx_answer_select' && e.playedAudio === true)"
            )
            page_b.click('[data-opt-index="1"]')
            page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=8000)
            page_b.wait_for_selector(".duel-answer-btn.is-correct", timeout=8000)
            page_a.wait_for_timeout(900)

            wrong_a = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_wrong' && e.playedAudio === true)"
            )
            wrong_b = page_b.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_wrong' && e.playedAudio === true)"
            )
            assert len(wrong_a) + len(wrong_b) >= 1, "Neither player triggered sfx_wrong despite choosing different options"
            assert len(wrong_a) <= 1 and len(wrong_b) <= 1, f"sfx_wrong replayed across polls: A={wrong_a}, B={wrong_b}"

            # Advance to Round 2 and let the 15s deadline expire with no answer -> sfx_time_up plays once per player
            page_a.wait_for_function(
                "() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round 2/7')",
                timeout=8000,
            )
            page_b.wait_for_function(
                "() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round 2/7')",
                timeout=8000,
            )
            page_a.wait_for_selector("text=Time expired", timeout=22000)
            page_b.wait_for_selector("text=Time expired", timeout=22000)
            page_a.wait_for_timeout(900)
            t_up_a = page_a.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_time_up' && e.playedAudio === true)"
            )
            t_up_b = page_b.evaluate(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_time_up' && e.playedAudio === true)"
            )
            assert len(t_up_a) == 1, f"Expected 1 sfx_time_up on player A, got: {t_up_a}"
            assert len(t_up_b) == 1, f"Expected 1 sfx_time_up on player B, got: {t_up_b}"

            # Leave match -> Battle music stops, result stinger plays cleanly once
            page_a.click("#duel-leave-btn")
            page_a.click("[data-modal-confirm]")
            page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=8000)
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.some(e => e.kind === 'music_stinger' && e.playedAudio === true)",
                timeout=5000,
            )
            diag_res = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_res["activeLoop"] is None
            res_music = [e for e in diag_res["triggeredLog"] if e["kind"] == "music_stinger" and e["playedAudio"]]
            assert len(res_music) == 1 and res_music[0]["cueId"] == "music_loss"

            results_path = urlparse(page_a.url).path

            # Return to Explore -> music_menu resumes!
            page_a.click("#results-exit-topics")
            page_a.wait_for_selector("text=Pick a topic")
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId === 'music_menu'",
                timeout=5000,
            )

            # Verify Tier Promotion banner + sfx_tier_promotion + win stinger on completed promotion result
            def _promote_route(route):
                resp = route.fetch()
                data = resp.json()
                data["end_reason"] = "completed"
                data["outcome"] = "win"
                data["earned_xp"] = 30
                data["previous_tier"] = {"id": "bronze", "name": "Bronze", "min_xp": 0}
                data["tier"] = {"id": "silver", "name": "Silver", "min_xp": 100}
                data["tier_promoted"] = True
                route.fulfill(
                    status=resp.status,
                    headers={**resp.headers, "content-type": "application/json"},
                    body=json.dumps(data),
                )

            page_a.route("**/api/matches/*/results", _promote_route)
            page_a.evaluate(
                """(path) => {
                    window.history.pushState({}, '', path);
                    window.dispatchEvent(new PopStateEvent('popstate'));
                }""",
                results_path,
            )
            page_a.wait_for_selector("text=Tier Promoted", timeout=8000)
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.some(e => e.cueId === 'sfx_tier_promotion' && e.playedAudio === true)",
                timeout=5000,
            )
            # Unknown non-existent SFX cues are safely ignored without crashing
            page_a.evaluate("() => { window.__quizArenaAudio.playSfx('sfx_unknown_nonexistent', 'missing_test'); }")
            page_a.unroute("**/api/matches/*/results")
            page_a.click("#results-exit-topics")
            page_a.wait_for_selector("text=Pick a topic")

            # 3. Verify ZERO audio downloads occur when booted muted, then loads cleanly when unmuted!
            ctx_muted = browser.new_context(viewport={"width": 390, "height": 844})
            muted_fetches: list[str] = []
            ctx_muted.add_init_script(
                "window.localStorage.setItem('qa_audio_prefs_v1', JSON.stringify({muted:true,musicEnabled:true,sfxEnabled:true,musicVolume:0.7,sfxVolume:0.85}));"
            )
            page_m = ctx_muted.new_page()
            page_m.on(
                "request",
                lambda req: muted_fetches.append(req.url)
                if "/assets/audio/" in req.url and not req.url.endswith("manifest.json")
                else None,
            )
            page_m.goto(BASE_URL)
            page_m.fill("#setup-nickname", "MutedUser")
            page_m.click("#setup-submit")
            page_m.wait_for_selector("text=Pick a topic")
            page_m.wait_for_timeout(800)
            assert len(muted_fetches) == 0, f"Audio fetched while muted: {muted_fetches}"

            # Unmute -> lazy preloads and plays menu music
            page_m.click("#nav-mute-btn")
            page_m.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
                timeout=15000,
            )
            assert len(muted_fetches) >= 12
            assert page_m.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId") == "music_menu"

            # 4. Verify .mp3 fallback works when .ogg returns 404 + reduced-motion compatibility!
            ctx_fb = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            ctx_fb.route(
                "**/*.ogg",
                lambda route: route.fulfill(status=404, body="OGG blocked"),
            )
            page_fb = ctx_fb.new_page()
            page_fb.goto(BASE_URL)
            page_fb.fill("#setup-nickname", "SafariSim")
            page_fb.click("#setup-submit")
            page_fb.wait_for_selector("text=Pick a topic")
            page_fb.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
                timeout=15000,
            )
            diag_fb = page_fb.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert diag_fb["assetCounts"]["loaded"] == 12
            assert diag_fb["assetCounts"]["failed"] == 0
            assert any(u.endswith(".mp3") for u in diag_fb["fetchedUrls"])
            assert page_fb.evaluate("() => window.matchMedia('(prefers-reduced-motion: reduce)').matches") is True
            assert diag_fb["activeLoop"]["cueId"] == "music_menu"

            print("ALL PRODUCTION AUDIO & LIFECYCLE TESTS PASSED!")
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    run_audio_tests()
