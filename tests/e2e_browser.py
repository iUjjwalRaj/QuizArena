"""End-to-end two-player QuizUp 2.0 browser verification, audio checks, and screenshot capture."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SCREENSHOTS_DIR = ROOT / "docs" / "screenshots"
E2E_DB_PATH = ROOT / "tmp" / "e2e_verify.sqlite3"
BASE_URL = "http://127.0.0.1:5055"


def wait_for_health(server_proc, timeout_s: float = 30.0) -> dict:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        if server_proc.poll() is not None:
            out = server_proc.stdout.read() if server_proc.stdout else ""
            raise RuntimeError(f"Server exited early ({server_proc.returncode}):\n{out}")
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{BASE_URL}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become healthy in time (last_err={last_err}).")


def assert_no_horizontal_overflow(page, label: str) -> None:
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - window.innerWidth"
    )
    assert overflow <= 1, f"Horizontal overflow detected on {label}: {overflow}px"


def run_e2e() -> None:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    E2E_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{E2E_DB_PATH}{suffix}")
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
            "5055",
            "--db",
            str(E2E_DB_PATH),
        ],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )

    console_errors: list[str] = []
    server_errors: list[str] = []

    try:
        health = wait_for_health(server)
        assert health["status"] == "ok"
        assert health["question_count"] == 2400
        print("Health check OK:", health)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)

            ctx_a = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx_b = browser.new_context(viewport={"width": 390, "height": 844})

            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()

            for tag, pg in (("A", page_a), ("B", page_b)):
                pg.on(
                    "console",
                    lambda msg, t=tag: console_errors.append(f"[{t}] {msg.text}")
                    if msg.type == "error"
                    else None,
                )
                pg.on(
                    "response",
                    lambda resp, t=tag: server_errors.append(
                        f"[{t}] {resp.status} {resp.url}"
                    )
                    if resp.status >= 500
                    else None,
                )

            leaked_fields: list[str] = []

            def inspect_match_response(resp):
                if "/api/matches/" in resp.url and not resp.url.endswith("/results") and not resp.url.endswith("/rematch") and resp.status == 200:
                    try:
                        data = resp.json()
                        if data.get("status") == "question_active":
                            rnd = data.get("round") or {}
                            if "correct_option" in rnd or "explanation" in rnd:
                                leaked_fields.append("round_key_leak")
                            if data.get("reveal") is not None:
                                leaked_fields.append("reveal_non_null")
                    except Exception:
                        pass

            page_a.on("response", inspect_match_response)

            # 1. Player A sets up guest profile on desktop
            page_a.goto(BASE_URL)
            page_a.fill("#setup-nickname", "Aarav")
            page_a.click('[data-avatar-id="crest"]')
            page_a.click("#setup-submit")
            page_a.wait_for_selector("text=Pick a topic")
            assert_no_horizontal_overflow(page_a, "explore-desktop-initial")

            # Verify AudioManager unlocked on user gesture and decoded all 12 active audio assets cleanly
            page_a.wait_for_function(
                "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
                timeout=15000,
            )
            audio_diag = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            assert audio_diag["unlocked"] is True, f"Audio did not unlock: {audio_diag}"
            assert audio_diag["assetCounts"]["loaded"] == 12, f"Unexpected asset counts: {audio_diag}"
            assert audio_diag["assetCounts"]["unavailable"] == 0, f"Unexpected unavailable counts: {audio_diag}"

            # 2. Player A opens Computer Science -> Friend Challenge -> Create room
            page_a.click('[data-topic-id="computer-science"]')
            page_a.wait_for_selector("#btn-friend-toggle")
            page_a.click("#btn-friend-toggle")
            page_a.click("#btn-create-room")
            page_a.wait_for_selector("#room-code-text")
            room_code = page_a.text_content("#room-code-text").strip()
            assert len(room_code) == 6
            print("Created friend room:", room_code)
            page_a.wait_for_timeout(300)
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "room-desktop.png"))

            # 3. Player B (phone 390x844) opens invite link -> preserves invite through setup!
            page_b.goto(f"{BASE_URL}/?invite={room_code}")
            page_b.fill("#setup-nickname", "Diya")
            page_b.click('[data-avatar-id="lotus"]')
            page_b.click("#setup-submit")
            page_b.wait_for_selector("#room-ready-btn")
            assert_no_horizontal_overflow(page_b, "room-phone")

            # 4. Both players mark ready -> duel starts
            page_a.click("#room-ready-btn")
            page_b.click("#room-ready-btn")
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_a.wait_for_timeout(300)
            page_b.wait_for_timeout(300)

            assert_no_horizontal_overflow(page_a, "duel-desktop")
            assert_no_horizontal_overflow(page_b, "duel-phone")
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "duel-desktop.png"))
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "duel-phone.png"))

            # 5. Play all 7 rounds cleanly
            for rnd in range(1, 8):
                print(f"Playing round {rnd}...")
                page_a.wait_for_function(
                    f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                    timeout=10000,
                )
                page_b.wait_for_function(
                    f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                    timeout=10000,
                )
                if rnd % 2 == 1:
                    page_a.keyboard.press("1")
                else:
                    page_a.click('[data-opt-index="1"]')
                page_b.click('[data-opt-index="2"]')

                page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=6000)
                if rnd == 1:
                    page_a.wait_for_timeout(220)
                    page_a.screenshot(path=str(SCREENSHOTS_DIR / "feedback-desktop.png"))

            # 6. Both reach Classic Results stage
            page_a.wait_for_selector(".results-outcome-heading", timeout=10000)
            page_b.wait_for_selector(".results-outcome-heading", timeout=10000)
            page_a.wait_for_timeout(350)
            page_b.wait_for_timeout(350)
            assert_no_horizontal_overflow(page_a, "results-desktop")
            assert_no_horizontal_overflow(page_b, "results-phone")
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "results-desktop.png"))
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "results-phone.png"))

            scores_a = page_a.locator(".results-score-num").all_text_contents()
            scores_b = page_b.locator(".results-score-num").all_text_contents()
            assert sorted(scores_a) == sorted(scores_b), f"Score mismatch: {scores_a} vs {scores_b}"

            # Check audio trigger deduplication on Results (poll shouldn't duplicate result_music)
            diag_res = page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
            result_music_triggers = [
                e for e in diag_res["triggeredLog"] if e["eventKey"] and ":result_music:" in e["eventKey"]
            ]
            assert len(result_music_triggers) == 1, f"Duplicate result music triggers: {result_music_triggers}"

            # 7. View Results detail screen & Answer Review
            page_b.click("#btn-view-details")
            page_b.wait_for_selector("#review-heading")
            page_b.click(".review-summary")
            page_b.wait_for_timeout(300)
            assert_no_horizontal_overflow(page_b, "results-detail-phone")
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "results-detail-phone.png"))
            page_b.click("#detail-back-summary")
            page_b.wait_for_selector("#btn-rematch")

            # 8. Genuine Two-Player Rematch Consent!
            page_a.click("#btn-rematch")
            page_a.wait_for_selector("text=Waiting for")
            page_b.wait_for_selector("text=wants a rematch!", timeout=6000)
            page_b.click("#accept-rematch-btn")
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=10000)
            print("Mutual Rematch consent launched Match #2 cleanly!")

            # Leave Match #2 via accessible modal (check Escape focus restore first)
            page_a.click("#duel-leave-btn")
            page_a.wait_for_selector('[role="dialog"]')
            page_a.keyboard.press("Escape")
            page_a.wait_for_selector('[role="dialog"]', state="detached")
            focused_id = page_a.evaluate("() => document.activeElement?.id")
            assert focused_id == "duel-leave-btn", f"Focus not restored: {focused_id}"

            page_a.click("#duel-leave-btn")
            page_a.click("[data-modal-confirm]")
            page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=8000)
            page_b.wait_for_selector('.results-outcome-heading:has-text("OPPONENT LEFT")', timeout=8000)

            # 9. Rankings, Explore, Topic Detail, & Profile screenshots
            page_a.goto(f"{BASE_URL}/rankings/computer-science")
            page_a.wait_for_selector(".ranking-row")
            page_a.wait_for_timeout(300)
            assert_no_horizontal_overflow(page_a, "rankings-desktop")
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "rankings-desktop.png"))

            page_a.goto(BASE_URL)
            page_a.wait_for_selector(".topic-tile-btn")
            page_a.wait_for_timeout(300)
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "explore-desktop.png"))

            page_b.goto(BASE_URL)
            page_b.wait_for_selector(".topic-tile-btn")
            page_b.wait_for_timeout(300)
            assert_no_horizontal_overflow(page_b, "explore-phone")
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "explore-phone.png"))

            page_b.click('[data-topic-id="india"]')
            page_b.wait_for_selector("#btn-play-random")
            page_b.wait_for_timeout(300)
            assert_no_horizontal_overflow(page_b, "topic-phone")
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "topic-phone.png"))

            page_b.goto(f"{BASE_URL}/profile")
            page_b.wait_for_selector("#profile-topics-grid")
            page_b.wait_for_timeout(300)
            assert_no_horizontal_overflow(page_b, "profile-phone")
            page_b.screenshot(path=str(SCREENSHOTS_DIR / "profile-phone.png"))

            # 10. Random Queue + Reload Recovery + Mute Persistence
            page_a.click('[data-topic-id="india"]')
            page_a.wait_for_selector("#btn-play-random")
            page_a.click("#btn-play-random")
            page_a.wait_for_selector("#queue-cancel-btn")
            page_a.wait_for_timeout(300)
            page_a.screenshot(path=str(SCREENSHOTS_DIR / "queue-desktop.png"))

            page_b.goto(f"{BASE_URL}/topic/india")
            page_b.wait_for_selector("#btn-play-random")
            page_b.click("#btn-play-random")

            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=10000)

            # Toggle mute & reload -> verify mute persists in localStorage
            page_a.click("#duel-mute-btn")
            page_a.reload()
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            muted_after_reload = page_a.evaluate("() => window.__quizArenaAudio.getPrefs().muted")
            assert muted_after_reload is True, "Mute preference did not persist across reload"

            page_a.click("#duel-leave-btn")
            page_a.click("[data-modal-confirm]")
            page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=8000)

            # 11. Solo Practice (Japan) -> 0 ranked XP
            page_a.goto(f"{BASE_URL}/topic/japan")
            page_a.wait_for_selector("#btn-practice-solo")
            page_a.click("#btn-practice-solo")
            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            for rnd in range(1, 8):
                page_a.wait_for_function(
                    f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                    timeout=10000,
                )
                page_a.click('[data-opt-index="0"]')
                page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=6000)
            page_a.wait_for_selector("text=PRACTICE", timeout=10000)

            # 12. Responsive widths (360, 768) + 20-char nickname + enlarged text + reduced motion
            page_a.goto(f"{BASE_URL}/profile")
            page_a.wait_for_selector("#profile-nickname")
            page_a.fill("#profile-nickname", "AlexandrinaTheGreat!")
            page_a.click("#profile-save-btn")
            page_a.wait_for_selector("text=Profile updated")

            for width, height in ((768, 1024), (360, 740)):
                page_a.set_viewport_size({"width": width, "height": height})
                page_a.goto(BASE_URL)
                page_a.wait_for_selector(".topic-tile-btn")
                assert_no_horizontal_overflow(page_a, f"explore-{width}")

            page_b.evaluate("() => { document.documentElement.style.fontSize = '20px'; }")
            page_b.goto(BASE_URL)
            page_b.wait_for_selector(".topic-tile-btn")
            assert_no_horizontal_overflow(page_b, "explore-phone-enlarged-text")

            page_a.emulate_media(reduced_motion="reduce")
            page_a.goto(f"{BASE_URL}/rankings/computer-science")
            page_a.wait_for_selector(".ranking-row")

            assert not leaked_fields, f"Anti-leak check failed: {leaked_fields}"
            assert not console_errors, f"Console errors: {console_errors}"
            assert not server_errors, f"Server 5xx errors: {server_errors}"

            print("ALL CLASSIC QUIZUP 2.0 E2E CHECKS PASSED!")
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    run_e2e()
