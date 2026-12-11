/** Random matchmaking queue screen styled in the dark classic QuizUp transition family. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { renderAvatarBadge, uiIcon } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState } from "../store.js";

export function renderQueueScreen(topicId) {
  updateChrome({ mode: "duel", activeNav: "explore", showNav: false });
  audioManager.clearLoopingMusic(220);

  const main = document.getElementById("main-view");
  const topic = getState().topics.find((t) => t.topic_id === topicId);
  const me = getState().player;

  let destroyed = false;
  let pollTimer = 0;
  let activeController = null;
  let matchedTransitioning = false;
  let busyAction = false;
  let queuedForMs = 0;

  main.innerHTML = `
    <div class="match-wait-stage view-enter">
      <div class="match-wait-inner stack-lg" style="text-align:center; padding-top:32px;" aria-live="polite">
        <div id="queue-stage" class="stack-sm">
          <div style="width:64px; height:64px; margin:0 auto; border-radius:50%; background:rgba(240,85,87,0.2); border:2px solid var(--header-coral); display:flex; align-items:center; justify-content:center; color:#FFFFFF;" class="pulse-ring">
            ${uiIcon("search")}
          </div>
          <h1 style="margin:8px 0 4px; font-size:1.75rem; font-weight:800;">Finding Opponent...</h1>
          <p style="margin:0; color:#9FA5B0;">Topic: <strong style="color:#FFFFFF;">${escapeHtml(topic ? topic.topic_name : topicId)}</strong></p>
        </div>

        <div class="player-slot" style="justify-content:center; max-width:320px; margin:20px auto 0;">
          <div class="player-slot-id">
            ${renderAvatarBadge(me?.avatar_id, "md")}
            <span class="player-slot-name">${escapeHtml(me?.nickname || "Guest")}</span>
          </div>
        </div>

        <div id="queue-warning" class="duel-banner" role="alert" hidden></div>

        <div id="queue-long-wait" class="stack-sm" hidden>
          <p style="margin:0; color:#9FA5B0; font-size:0.9rem;">No waiting opponent found yet. You can keep waiting or switch:</p>
          <div class="row-wrap" style="justify-content:center;">
            <button type="button" class="qu-btn qu-btn-dark-ghost" id="queue-switch-friend">Invite a Friend</button>
            <button type="button" class="qu-btn qu-btn-dark-ghost" id="queue-switch-practice">Practice Solo</button>
          </div>
        </div>

        <div>
          <button type="button" class="qu-btn qu-btn-dark-ghost" id="queue-cancel-btn">Cancel Search</button>
        </div>
      </div>
    </div>
  `;

  const stageEl = main.querySelector("#queue-stage");
  const warningEl = main.querySelector("#queue-warning");
  const longWaitEl = main.querySelector("#queue-long-wait");
  const cancelBtn = main.querySelector("#queue-cancel-btn");
  const friendBtn = main.querySelector("#queue-switch-friend");
  const practiceBtn = main.querySelector("#queue-switch-practice");

  function showMatchedAndEnter(matchPayload) {
    if (matchedTransitioning || destroyed) return;
    matchedTransitioning = true;
    window.clearTimeout(pollTimer);
    audioManager.playSfx("sfx_match_found", `${matchPayload.match_id}:found`);
    const opp = matchPayload?.opponent;
    stageEl.innerHTML = `
      <div class="portrait-pop stack-sm">
        <p style="margin:0; font-weight:800; color:var(--duel-green); letter-spacing:0.06em;">OPPONENT FOUND</p>
        <h1 style="margin:4px 0; font-size:1.85rem; font-weight:800;">
          ${escapeHtml(opp ? `vs ${opp.nickname}` : "Match Ready")}
        </h1>
      </div>
    `;
    announceSR("Opponent found. Entering match.");
    window.setTimeout(() => {
      if (!destroyed) {
        navigate(`/match/${encodeURIComponent(matchPayload.match_id)}`, { replace: true });
      }
    }, 280);
  }

  async function pollOnce() {
    if (destroyed || matchedTransitioning) return;
    if (activeController) activeController.abort();
    activeController = new AbortController();

    try {
      const res = await api.getQueueStatus({ signal: activeController.signal });
      if (destroyed || matchedTransitioning) return;
      warningEl.hidden = true;

      if (res.status === "matched" && res.match) {
        showMatchedAndEnter(res.match);
        return;
      }
      if (res.status === "idle") {
        navigate(`/topic/${encodeURIComponent(topicId)}`, { replace: true });
        return;
      }

      queuedForMs = res.queued_for_ms || queuedForMs;
      if (queuedForMs >= 8000) {
        longWaitEl.hidden = false;
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      warningEl.textContent = err.message || "Reconnecting to queue...";
      warningEl.hidden = false;
    }

    if (!destroyed && !matchedTransitioning) {
      pollTimer = window.setTimeout(pollOnce, getState().pollIntervalMs || 750);
    }
  }

  async function atomicCancelAndRun(nextFn) {
    if (busyAction || matchedTransitioning) return;
    busyAction = true;
    cancelBtn.disabled = true;
    friendBtn.disabled = true;
    practiceBtn.disabled = true;
    window.clearTimeout(pollTimer);
    if (activeController) activeController.abort();

    try {
      const res = await api.cancelQueue();
      if (destroyed) return;
      if (res.status === "matched" && res.match) {
        showMatchedAndEnter(res.match);
        return;
      }
      await nextFn();
    } catch (err) {
      warningEl.textContent = err.message || "Could not cancel queue.";
      warningEl.hidden = false;
      busyAction = false;
      cancelBtn.disabled = false;
      friendBtn.disabled = false;
      practiceBtn.disabled = false;
      pollTimer = window.setTimeout(pollOnce, 750);
    }
  }

  cancelBtn.addEventListener("click", () =>
    atomicCancelAndRun(async () => {
      navigate(`/topic/${encodeURIComponent(topicId)}`, { replace: true });
    })
  );

  friendBtn.addEventListener("click", () =>
    atomicCancelAndRun(async () => {
      const room = await api.createRoom(topicId);
      navigate(`/room/${encodeURIComponent(room.code)}`, { replace: true });
    })
  );

  practiceBtn.addEventListener("click", () =>
    atomicCancelAndRun(async () => {
      const match = await api.startPractice(topicId);
      navigate(`/match/${encodeURIComponent(match.match_id)}`, { replace: true });
    })
  );

  pollOnce();

  return {
    destroy() {
      destroyed = true;
      window.clearTimeout(pollTimer);
      if (activeController) activeController.abort();
    },
  };
}
