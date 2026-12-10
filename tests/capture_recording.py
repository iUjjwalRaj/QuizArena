"""Capture a short phone-sized (390x844) video of Round 7 -> Reveal -> Results transition.

Uses Chrome DevTools Page.startScreencast + Homebrew ffmpeg so no Playwright binary
cache modifications are required.
NOTE: Visual frames only (silent / no captured system audio).
"""

from __future__ import annotations

import base64
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_MP4 = ROOT / "docs" / "recordings" / "final-round-to-results.mp4"
RAW_FRAMES_DIR = ROOT / "tmp" / "rec_frames"
REC_DB = ROOT / "tmp" / "rec_verify.sqlite3"
BASE_URL = "http://127.0.0.1:5057"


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


def capture() -> None:
    OUT_MP4.parent.mkdir(parents=True, exist_ok=True)
    if RAW_FRAMES_DIR.exists():
        shutil.rmtree(RAW_FRAMES_DIR)
    RAW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{REC_DB}{suffix}")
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
            "5057",
            "--db",
            str(REC_DB),
        ],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )

    try:
        wait_for_health(server)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            ctx_a = browser.new_context(viewport={"width": 390, "height": 844})
            ctx_b = browser.new_context(viewport={"width": 390, "height": 844})

            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()
            page_a.set_default_timeout(60000)
            page_b.set_default_timeout(60000)

            page_a.goto(BASE_URL)
            page_a.fill("#setup-nickname", "Aarav")
            page_a.click('[data-avatar-id="crest"]')
            page_a.click("#setup-submit")
            page_a.wait_for_selector("text=Pick a topic")

            page_b.goto(BASE_URL)
            page_b.fill("#setup-nickname", "Diya")
            page_b.click('[data-avatar-id="lotus"]')
            page_b.click("#setup-submit")
            page_b.wait_for_selector("text=Pick a topic")

            page_a.click('[data-topic-id="computer-science"]')
            page_a.click("#btn-play-random")
            page_b.click('[data-topic-id="computer-science"]')
            page_b.click("#btn-play-random")

            page_a.wait_for_selector(".duel-question-prompt", timeout=10000)
            page_b.wait_for_selector(".duel-question-prompt", timeout=10000)

            frames: list[tuple[float, Path]] = []
            cdp = ctx_a.new_cdp_session(page_a)
            recording = False

            def on_frame(params):
                session_id = params["sessionId"]
                cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
                if not recording:
                    return
                idx = len(frames)
                fpath = RAW_FRAMES_DIR / f"frame_{idx:04d}.png"
                fpath.write_bytes(base64.b64decode(params["data"]))
                frames.append((time.monotonic(), fpath))

            cdp.on("Page.screencastFrame", on_frame)

            for rnd in range(1, 8):
                page_a.wait_for_function(
                    f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                    timeout=10000,
                )
                page_b.wait_for_function(
                    f"() => document.querySelector('#duel-topic-tag')?.textContent?.includes('Round {rnd}/7')",
                    timeout=10000,
                )
                if rnd == 7:
                    recording = True
                    cdp.send(
                        "Page.startScreencast",
                        {"format": "png", "everyNthFrame": 1},
                    )
                    page_a.wait_for_timeout(1200)
                page_a.click('[data-opt-index="0"]')
                page_b.click('[data-opt-index="1"]')
                page_a.wait_for_selector(".duel-answer-btn.is-correct", timeout=6000)

            page_a.wait_for_selector(".results-outcome-heading", timeout=10000)
            page_a.wait_for_timeout(1600)
            recording = False
            cdp.send("Page.stopScreencast")

            ctx_a.close()
            ctx_b.close()
            browser.close()

        assert len(frames) >= 4, f"Too few screencast frames captured: {len(frames)}"

        concat_txt = RAW_FRAMES_DIR / "concat.txt"
        lines: list[str] = []
        for i, (ts, fpath) in enumerate(frames):
            dur = (
                max(0.04, frames[i + 1][0] - ts)
                if i + 1 < len(frames)
                else 0.6
            )
            lines.append(f"file '{fpath}'\nduration {dur:.4f}\n")
        # ffmpeg concat demuxer requires repeating the final file entry
        lines.append(f"file '{frames[-1][1]}'\n")
        concat_txt.write_text("".join(lines), encoding="utf-8")

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-vf",
                "scale=390:844:force_original_aspect_ratio=decrease,pad=390:844:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
                "-r",
                "24",
                "-c:v",
                "libx264",
                "-movflags",
                "+faststart",
                "-an",
                str(OUT_MP4),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        print(
            f"Captured silent recording ({len(frames)} frames, {OUT_MP4.stat().st_size} bytes): {OUT_MP4}"
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    capture()
