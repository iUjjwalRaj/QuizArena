"""Public cross-domain two-browser Playwright verification for QuizArena on Cloudflare Workers.

Browser Context A connects to https://quiz.ujjwalraj.online (1440x900 desktop).
Browser Context B connects to https://quiz.feminismindia.com (390x844 phone).
Verifies static assets, deep links, security/CSRF/cookies, cross-domain friend duel,
7-round scoring & anti-leak, retried answer idempotency, shared rankings, mutual rematch,
reload recovery, forfeit, cross-domain random queue, mobile layout, audio state,
and live persistence + active-match survival across a forced redeployment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

DOMAIN_A = os.environ.get("QUIZARENA_URL_A", "https://quiz.ujjwalraj.online").rstrip("/")
DOMAIN_B = os.environ.get("QUIZARENA_URL_B", "https://quiz.feminismindia.com").rstrip("/")
DEPLOY_DIR = Path(os.environ.get("QUIZARENA_DEPLOY_DIR", "/tmp/quizarena-deploy"))


def _http_get(url: str) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "QuizArena-Verify/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()}
        return exc.code, headers, exc.read().decode("utf-8", errors="replace")


def _assert_no_overflow(page, label: str) -> None:
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - window.innerWidth"
    )
    assert overflow <= 1, f"Horizontal overflow on {label}: {overflow}px"


def run_verification() -> dict:
    summary: dict = {"domain_a": DOMAIN_A, "domain_b": DOMAIN_B, "checks": {}}

    # 1. HTTP-level checks on both custom domains
    for tag, base in (("A", DOMAIN_A), ("B", DOMAIN_B)):
        st, hdrs, body = _http_get(f"{base}/api/health")
        assert st == 200, f"[{tag}] /api/health returned {st}: {body}"
        assert hdrs.get("cache-control") == "no-store", f"[{tag}] missing no-store: {hdrs}"
        health = json.loads(body)
        assert health["status"] == "ok"
        assert health["storage"] == "durable_object_sqlite"
        assert health["question_count"] == 2400
        assert health["topic_count"] == 6

        st404, hdrs404, body404 = _http_get(f"{base}/api/does-not-exist")
        assert st404 == 404, f"[{tag}] unknown API returned {st404}"
        assert hdrs404.get("cache-control") == "no-store"
        assert json.loads(body404)["error"]["code"] == "NOT_FOUND"

        st_spa, _, body_spa = _http_get(f"{base}/topic/computer-science")
        assert st_spa == 200 and "QuizArena" in body_spa

        for priv_path in ("/backend/data/questions.json", "/backend/data/computer-science.json"):
            _, _, leak_chk = _http_get(f"{base}{priv_path}")
            assert '"correct_index"' not in leak_chk, f"[{tag}] private {priv_path} exposed!"

        st_man, _, body_man = _http_get(f"{base}/assets/audio/manifest.json")
        assert st_man == 200
        man = json.loads(body_man)
        ready_cues = [c for c in man["cues"] if c.get("status") == "ready"]
        assert len(ready_cues) == 12, f"[{tag}] expected 12 ready cues, got {len(ready_cues)}"
        cue_by_id = {c["id"]: c for c in ready_cues}
        # Verify Opus .ogg and fallback .mp3 return 200 OK with proper MIME types including new SFX cues
        for cid in ("music_menu", "sfx_wrong", "sfx_time_up"):
            for sample_path, expected_mime in (
                (cue_by_id[cid]["path"], "audio/ogg"),
                (cue_by_id[cid]["fallback_path"], "audio/mpeg"),
            ):
                st_aud, hdrs_aud, _ = _http_get(f"{base}{sample_path}")
                assert st_aud == 200, f"[{tag}] audio fetch failed: {sample_path} -> {st_aud}"
                ctype = hdrs_aud.get("content-type", "").lower()
                assert expected_mime in ctype or "audio/" in ctype, f"[{tag}] bad MIME for {sample_path}: {ctype}"

        # Check Set-Cookie security attributes directly via POST /api/session/setup? No — Playwright checks live UI setup!
    summary["checks"]["health_and_routes"] = "PASS"
    print("[1/9] Health, SPA deep links, 404 JSON, no-store, and private asset isolation passed on both domains.")

    console_errors: list[str] = []
    server_errors: list[str] = []
    leaked_fields: list[str] = []
    setup_set_cookies: dict[str, str] = {}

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

            def _on_resp(resp, t=tag):
                if resp.status >= 500:
                    server_errors.append(f"[{t}] {resp.status} {resp.url}")
                if resp.url.endswith("/api/session/setup") and resp.status in (200, 201):
                    sc = resp.headers.get("set-cookie", "")
                    if sc:
                        setup_set_cookies[t] = sc
                if (
                    "/api/matches/" in resp.url
                    and not resp.url.endswith("/results")
                    and not resp.url.endswith("/rematch")
                    and resp.status == 200
                ):
                    try:
                        data = resp.json()
                        if data.get("status") == "question_active":
                            rnd = data.get("round") or {}
                            if "correct_option" in rnd or "explanation" in rnd:
                                leaked_fields.append(f"[{t}] round_key_leak")
                            if data.get("reveal") is not None:
                                leaked_fields.append(f"[{t}] reveal_non_null")
                    except Exception:
                        pass

            pg.on("response", _on_resp)

        # 2. Independent guest setup on BOTH domains + cookie attributes + reload persistence
        page_a.goto(DOMAIN_A, wait_until="networkidle")
        page_a.fill("#setup-nickname", "CF Verify A")
        page_a.click('[data-avatar-id="crest"]')
        page_a.click("#setup-submit")
        page_a.wait_for_selector("text=Pick a topic", timeout=15000)

        page_b.goto(DOMAIN_B, wait_until="networkidle")
        page_b.fill("#setup-nickname", "CF Verify B")
        page_b.click('[data-avatar-id="lotus"]')
        page_b.click("#setup-submit")
        page_b.wait_for_selector("text=Pick a topic", timeout=15000)
        _assert_no_overflow(page_b, "explore-phone")

        # Verify all 12 production audio cues decode cleanly on BOTH custom domains
        page_a.wait_for_function(
            "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
            timeout=20000,
        )
        page_b.wait_for_function(
            "() => window.__quizArenaAudio.getDiagnostics().assetCounts.loaded === 12",
            timeout=20000,
        )
        assert page_a.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId") == "music_menu"
        assert page_b.evaluate("() => window.__quizArenaAudio.getDiagnostics().activeLoop?.cueId") == "music_menu"

        # Verify host-only Secure HttpOnly SameSite=Lax cookies in each browser context
        cookies_a = [c for c in ctx_a.cookies(DOMAIN_A) if c["name"] == "qa_session"]
        cookies_b = [c for c in ctx_b.cookies(DOMAIN_B) if c["name"] == "qa_session"]
        assert len(cookies_a) == 1 and cookies_a[0]["secure"] and cookies_a[0]["httpOnly"] and cookies_a[0]["sameSite"] == "Lax"
        assert len(cookies_b) == 1 and cookies_b[0]["secure"] and cookies_b[0]["httpOnly"] and cookies_b[0]["sameSite"] == "Lax"
        assert cookies_a[0]["value"] != cookies_b[0]["value"]
        assert "Domain=" not in setup_set_cookies.get("A", "")
        assert "Domain=" not in setup_set_cookies.get("B", "")

        # Verify session survives reload on each domain independently
        page_a.reload(wait_until="networkidle")
        page_a.wait_for_selector("text=Pick a topic", timeout=15000)
        page_b.reload(wait_until="networkidle")
        page_b.wait_for_selector("text=Pick a topic", timeout=15000)

        # Verify cross-origin state-changing request from Domain A -> Domain B is rejected (403 ORIGIN_MISMATCH)
        cors_req = urllib.request.Request(
            f"{DOMAIN_B}/api/rooms",
            data=json.dumps({"topic_id": "india"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "User-Agent": "QuizArena-Verify/1.0",
                "X-QuizArena-Request": "1",
                "Origin": DOMAIN_A,
                "Cookie": f"qa_session={cookies_b[0]['value']}",
            },
            method="POST",
        )
        try:
            urllib.request.urlopen(cors_req, timeout=15)
            raise AssertionError("Cross-origin POST unexpectedly succeeded")
        except urllib.error.HTTPError as exc:
            assert exc.code == 403, f"Expected 403 ORIGIN_MISMATCH, got {exc.code}"
            err_payload = json.loads(exc.read().decode("utf-8"))
            assert err_payload["error"]["code"] == "ORIGIN_MISMATCH"
        summary["checks"]["guest_cookies_and_origin"] = "PASS"
        print("[2/9] Guest identities, Secure/HttpOnly/SameSite=Lax host cookies, reload persistence, and Origin check passed.")

        # 3. Friend room created on Domain A, joined by code from Domain B
        page_a.click('[data-topic-id="computer-science"]')
        page_a.wait_for_selector("#btn-friend-toggle", timeout=10000)
        page_a.click("#btn-friend-toggle")
        page_a.click("#btn-create-room")
        page_a.wait_for_selector("#room-code-text", timeout=10000)
        room_code = page_a.text_content("#room-code-text").strip()
        assert len(room_code) == 6
        room_meta = page_a.evaluate(f"() => fetch('/api/rooms/{room_code}').then(r => r.json())")
        invite_url_a = page_a.evaluate("(p) => window.location.origin + p", room_meta["invite_path"])
        assert invite_url_a == f"{DOMAIN_A}/?invite={room_code}", f"Unexpected invite URL: {invite_url_a}"

        page_b.goto(f"{DOMAIN_B}/topic/computer-science", wait_until="networkidle")
        page_b.wait_for_selector("#btn-friend-toggle", timeout=10000)
        page_b.click("#btn-friend-toggle")
        page_b.fill("#join-code-input", room_code)
        page_b.click('#join-room-form button[type="submit"]')
        page_b.wait_for_selector("#room-ready-btn", timeout=10000)
        _assert_no_overflow(page_b, "room-phone")

        page_a.click("#room-ready-btn")
        page_b.click("#room-ready-btn")
        page_a.wait_for_selector(".duel-question-prompt", timeout=15000)
        page_b.wait_for_selector(".duel-question-prompt", timeout=15000)

        match_url_a = page_a.url
        match_url_b = page_b.url
        match_id_a = match_url_a.rstrip("/").split("/")[-1]
        match_id_b = match_url_b.rstrip("/").split("/")[-1]
        assert match_id_a == match_id_b, f"Cross-domain players in different matches: {match_id_a} vs {match_id_b}"
        summary["checks"]["cross_domain_friend_room"] = {"status": "PASS", "room_code": room_code, "match_id": match_id_a}
        print(f"[3/9] Cross-domain friend room ({room_code}) started shared match {match_id_a}.")

        # 4. Complete all 7 rounds + duplicate answer idempotency + same prompt/scores
        match1_prompts: list[str] = []
        for rnd in range(1, 8):
            page_a.wait_for_function(
                f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                timeout=15000,
            )
            page_b.wait_for_function(
                f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                timeout=15000,
            )
            prompt_a = page_a.text_content(".duel-question-prompt").strip()
            prompt_b = page_b.text_content(".duel-question-prompt").strip()
            assert prompt_a == prompt_b, f"Round {rnd} prompt mismatch: {prompt_a!r} vs {prompt_b!r}"
            match1_prompts.append(prompt_a)

            if rnd == 1:
                _assert_no_overflow(page_b, "duel-phone")
                # Explicit duplicate/retry idempotency check while round 1 is active
                dup_check = page_a.evaluate(
                    """async (mid) => {
                        const payload = {round_number: 1, selected_option: 0, request_id: "cf-verify-r1"};
                        const opts = {
                            method: "POST",
                            headers: {"Content-Type": "application/json", "X-QuizArena-Request": "1"},
                            body: JSON.stringify(payload),
                        };
                        const r1 = await fetch(`/api/matches/${mid}/answer`, opts);
                        const j1 = await r1.json();
                        const r2 = await fetch(`/api/matches/${mid}/answer`, opts);
                        const j2 = await r2.json();
                        return {s1: r1.status, s2: r2.status, dup2: j2?.answer_acceptance?.duplicate, score1: j1?.me?.score, score2: j2?.me?.score};
                    }""",
                    match_id_a,
                )
                assert dup_check["s1"] == 200 and dup_check["s2"] == 200
                assert dup_check["dup2"] is True, f"Retry not marked duplicate: {dup_check}"
                assert dup_check["score1"] == 0 and dup_check["score2"] == 0, f"Score leaked before reveal: {dup_check}"
            else:
                page_a.click('[data-opt-index="1"]')

            page_b.click('[data-opt-index="2"]')
            page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=10000)
            page_b.wait_for_selector(".duel-answer-btn.is-correct", timeout=10000)

        page_a.wait_for_selector(".results-outcome-heading", timeout=15000)
        page_b.wait_for_selector(".results-outcome-heading", timeout=15000)
        scores_a = page_a.locator(".results-score-num").all_text_contents()
        scores_b = page_b.locator(".results-score-num").all_text_contents()
        assert sorted(scores_a) == sorted(scores_b), f"Score mismatch: {scores_a} vs {scores_b}"
        assert not leaked_fields, f"Early answer/score leak detected: {leaked_fields}"
        wrong_triggers_a = page_a.evaluate(
            "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_wrong' && e.playedAudio === true).length"
        )
        wrong_triggers_b = page_b.evaluate(
            "() => window.__quizArenaAudio.getDiagnostics().triggeredLog.filter(e => e.cueId === 'sfx_wrong' && e.playedAudio === true).length"
        )
        assert wrong_triggers_a + wrong_triggers_b >= 1, "Expected live sfx_wrong trigger during 7-round match"
        summary["checks"]["full_duel_and_idempotency"] = {"status": "PASS", "scores": scores_a}
        print(f"[4/9] 7-round cross-domain duel completed with identical scores {scores_a}, zero leaks, and duplicate-retry idempotency.")

        # 5. Shared category rankings agree on BOTH domains
        lb_a = page_a.evaluate("() => fetch('/api/rankings/computer-science').then(r => r.json())")
        lb_b = page_b.evaluate("() => fetch('/api/rankings/computer-science').then(r => r.json())")
        names_xp_a = [(e["nickname"], e["xp"], e["completed_matches"]) for e in lb_a["entries"]]
        names_xp_b = [(e["nickname"], e["xp"], e["completed_matches"]) for e in lb_b["entries"]]
        assert names_xp_a == names_xp_b, f"Leaderboard mismatch across domains: {names_xp_a} vs {names_xp_b}"
        assert any(e[0] == "CF Verify A" for e in names_xp_a)
        assert any(e[0] == "CF Verify B" for e in names_xp_a)

        page_b.goto(f"{DOMAIN_B}/rankings/computer-science", wait_until="networkidle")
        page_b.wait_for_selector(".ranking-row", timeout=10000)
        _assert_no_overflow(page_b, "rankings-phone")
        summary["checks"]["shared_rankings"] = {"status": "PASS", "entries": names_xp_a}
        print(f"[5/9] Shared rankings identical on both domains: {names_xp_a}")

        # 6. Mutual rematch + mid-match reload recovery + voluntary leave forfeit
        page_b.goto(f"{DOMAIN_B}/results/{match_id_b}", wait_until="networkidle")
        page_b.wait_for_selector("#btn-rematch", timeout=10000)
        page_a.click("#btn-rematch")
        page_a.wait_for_selector("text=Waiting for", timeout=10000)
        page_b.wait_for_selector("#accept-rematch-btn", timeout=10000)
        page_b.click("#accept-rematch-btn")
        page_a.wait_for_selector(".duel-question-prompt", timeout=15000)
        page_b.wait_for_selector(".duel-question-prompt", timeout=15000)
        rematch_id = page_a.url.rstrip("/").split("/")[-1]
        assert rematch_id != match_id_a and rematch_id == page_b.url.rstrip("/").split("/")[-1]
        page_a.wait_for_function(
            "() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round 1/7')",
            timeout=15000,
        )
        rematch_r1_prompt = page_a.text_content(".duel-question-prompt").strip()
        assert rematch_r1_prompt not in match1_prompts, (
            f"Rematch repeated a Match 1 prompt immediately: {rematch_r1_prompt!r}"
        )

        # Reload Player A mid-match -> must recover exact rematch
        page_a.reload(wait_until="networkidle")
        page_a.wait_for_selector(".duel-question-prompt", timeout=15000)
        assert page_a.url.rstrip("/").split("/")[-1] == rematch_id

        # Toggle mute in phone Browser B during duel & verify preference persists + 12/12 loaded audio assets
        page_b.click("#duel-mute-btn")
        muted = page_b.evaluate("() => window.__quizArenaAudio.getPrefs().muted")
        diag_b = page_b.evaluate("() => window.__quizArenaAudio.getDiagnostics()")
        assert muted is True and diag_b["assetCounts"]["loaded"] == 12 and diag_b["assetCounts"]["unavailable"] == 0, diag_b

        # Leave rematch via confirmation modal -> FORFEIT / OPPONENT LEFT with 0 XP
        page_a.click("#duel-leave-btn")
        page_a.wait_for_selector("[data-modal-confirm]", timeout=5000)
        page_a.click("[data-modal-confirm]")
        page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=10000)
        page_b.wait_for_selector('.results-outcome-heading:has-text("OPPONENT LEFT")', timeout=10000)
        summary["checks"]["rematch_reload_forfeit_audio"] = {"status": "PASS", "rematch_id": rematch_id}
        print(f"[6/9] Mutual rematch ({rematch_id}), mid-match reload recovery, audio mute, and leave forfeit passed.")

        # 7 & 8. Cross-domain random matchmaking + LIVE REDEPLOYMENT during active match!
        page_a.goto(f"{DOMAIN_A}/topic/india", wait_until="networkidle")
        page_a.wait_for_selector("#btn-play-random", timeout=10000)
        page_a.click("#btn-play-random")
        page_a.wait_for_selector("#queue-cancel-btn", timeout=10000)

        page_b.goto(f"{DOMAIN_B}/topic/india", wait_until="networkidle")
        page_b.wait_for_selector("#btn-play-random", timeout=10000)
        page_b.click("#btn-play-random")

        page_a.wait_for_selector(".duel-question-prompt", timeout=15000)
        page_b.wait_for_selector(".duel-question-prompt", timeout=15000)
        random_match_id = page_a.url.rstrip("/").split("/")[-1]
        assert random_match_id == page_b.url.rstrip("/").split("/")[-1]
        summary["checks"]["cross_domain_random_match"] = {"status": "PASS", "match_id": random_match_id}
        print(f"[7/9] Cross-domain random matchmaking paired both domains into match {random_match_id}.")

        # Answer round 1 for A only, then trigger a live redeployment (`uv run pywrangler deploy`)
        # while BOTH clients continue natural browser polling!
        page_a.wait_for_function(
            "() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round 1/7')",
            timeout=15000,
        )
        page_a.click('[data-opt-index="0"]')
        page_a.wait_for_selector("text=Answer locked", timeout=10000)

        deploy_proc = subprocess.Popen(
            ["uv", "run", "pywrangler", "deploy"],
            cwd=str(DEPLOY_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        # Keep event loop pumping on both pages while deploy uploads & swaps Version ID
        while deploy_proc.poll() is None:
            page_a.wait_for_timeout(1200)
            page_b.wait_for_timeout(800)

        deploy_out = deploy_proc.stdout.read()
        assert deploy_proc.returncode == 0, f"Redeploy failed:\n{deploy_out}"
        ver_match = re.findall(r"Current Version ID:\s*([0-9a-f-]+)", deploy_out)
        new_version_id = ver_match[-1] if ver_match else "unknown"

        # Allow edge swap + DO reconstruction to settle, then verify active match WAS NOT CANCELED!
        page_a.wait_for_timeout(1500)
        page_b.wait_for_timeout(1500)
        post_deploy_state_a = page_a.evaluate(
            "async (mid) => (await fetch(`/api/matches/${mid}`)).json()",
            random_match_id,
        )
        assert post_deploy_state_a["status"] in ("question_active", "reveal"), (
            f"Active match was unexpectedly terminated on redeployment: {post_deploy_state_a}"
        )

        # Verify earlier computer-science rankings survived redeployment identically on both domains
        post_lb_a = page_a.evaluate("() => fetch('/api/rankings/computer-science').then(r => r.json())")
        post_lb_b = page_b.evaluate("() => fetch('/api/rankings/computer-science').then(r => r.json())")
        assert [
            (e["nickname"], e["xp"]) for e in post_lb_a["entries"]
        ] == [
            (e["nickname"], e["xp"]) for e in post_lb_b["entries"]
        ]
        assert any(e["nickname"] == "CF Verify A" for e in post_lb_a["entries"])

        # Cleanly close the active verification match via leave
        page_a.click("#duel-leave-btn")
        page_a.wait_for_selector("[data-modal-confirm]", timeout=5000)
        page_a.click("[data-modal-confirm]")
        page_a.wait_for_selector('.results-outcome-heading:has-text("FORFEIT")', timeout=10000)

        summary["checks"]["redeployment_persistence"] = {
            "status": "PASS",
            "new_version_id": new_version_id,
            "survived_match_status": post_deploy_state_a["status"],
            "survived_round": post_deploy_state_a["current_round"],
        }
        print(f"[8/9] Redeployment persistence passed (Version {new_version_id}, active match recovered in state {post_deploy_state_a['status']} round {post_deploy_state_a['current_round']}).")

        assert not console_errors, f"Console errors observed: {console_errors}"
        assert not server_errors, f"5xx responses observed: {server_errors}"
        summary["checks"]["console_and_5xx"] = "PASS (0 errors)"
        print("[9/9] Zero console errors, zero 5xx responses, mobile responsiveness verified.")

        browser.close()

    return summary


if __name__ == "__main__":
    result = run_verification()
    print("VERIFICATION SUMMARY:")
    print(json.dumps(result, indent=2))
