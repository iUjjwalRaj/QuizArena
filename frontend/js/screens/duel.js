/** Classic QuizUp 2.0 pure-black Duel arena with edge score bars, HUD, 2x2 grid, and synchronized audio. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { renderAvatarBadge, uiIcon } from "../components/icons.js";
import { showConfirmDialog } from "../components/modal.js";
import { updateChrome } from "../components/nav.js";
import { animateScoreNumber, createCountdownLoop, prefersReducedMotion } from "../motion.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState, syncServerClock } from "../store.js";

const MAX_POSSIBLE_SCORE = 7 * 150;

export function renderDuelScreen(matchId) {
  updateChrome({ mode: "duel", activeNav: "explore", showNav: false });

  const main = document.getElementById("main-view");

  let destroyed = false;
  let pollTimer = 0;
  let pollController = null;
  let latestVersion = -1;
  let currentState = null;

  let renderedPhaseKey = "";
  let pendingOption = null;
  let sendingRound = null;
  let networkErrorMsg = "";
  let consecutiveFailures = 0;

  let displayedMyScore = 0;
  let displayedOppScore = 0;
  let lastCountdownSec = null;

  main.innerHTML = `
    <div class="duel-viewport view-enter" id="duel-root">
      <div class="duel-edge-bar duel-edge-bar--left" aria-hidden="true">
        <div class="duel-edge-fill duel-edge-fill--left" id="duel-edge-left"></div>
      </div>
      <div class="duel-edge-bar duel-edge-bar--right" aria-hidden="true">
        <div class="duel-edge-fill duel-edge-fill--right" id="duel-edge-right"></div>
      </div>

      <div class="duel-top-bar" aria-hidden="true">
        <div class="duel-top-bar-fill" id="duel-top-bar-fill"></div>
      </div>

      <div class="duel-utility-row">
        <span class="duel-topic-tag" id="duel-topic-tag">Loading match...</span>
        <div class="duel-utility-actions">
          <button type="button" class="duel-mini-btn" id="duel-mute-btn" aria-label="Toggle mute"></button>
          <button type="button" class="duel-mini-btn" id="duel-leave-btn">Leave</button>
        </div>
      </div>

      <header id="duel-hud" class="duel-hud" hidden></header>

      <div id="duel-net-banner" class="duel-banner" role="alert" hidden></div>
      <div id="duel-opp-banner" class="duel-banner" hidden></div>

      <div id="duel-stage" class="duel-stage-body">
        <div class="duel-countdown-box">
          <p style="margin:0; color:#9FA5B0;">Connecting to arena...</p>
        </div>
      </div>
    </div>
  `;

  const topicTagEl = main.querySelector("#duel-topic-tag");
  const hudEl = main.querySelector("#duel-hud");
  const topBarFillEl = main.querySelector("#duel-top-bar-fill");
  const edgeLeftEl = main.querySelector("#duel-edge-left");
  const edgeRightEl = main.querySelector("#duel-edge-right");
  const netBannerEl = main.querySelector("#duel-net-banner");
  const oppBannerEl = main.querySelector("#duel-opp-banner");
  const stageEl = main.querySelector("#duel-stage");
  const leaveBtn = main.querySelector("#duel-leave-btn");
  const muteBtn = main.querySelector("#duel-mute-btn");

  function syncMuteIcon() {
    const muted = audioManager.getPrefs().muted;
    muteBtn.innerHTML = uiIcon(muted ? "soundOff" : "soundOn");
    muteBtn.setAttribute("aria-label", muted ? "Unmute audio" : "Mute audio");
  }
  syncMuteIcon();

  muteBtn.addEventListener("click", () => {
    audioManager.unlock();
    audioManager.toggleMute();
    syncMuteIcon();
  });

  const countdownLoop = createCountdownLoop({
    getBounds() {
      if (!currentState) return null;
      if (currentState.status === "countdown" || currentState.status === "question_active") {
        return {
          deadlineMs: currentState.phase_deadline_ms,
          totalMs: Math.max(1, currentState.phase_deadline_ms - currentState.phase_started_at_ms),
        };
      }
      return null;
    },
    onTick({ ratio, secondsLeft }) {
      if (!currentState) return;
      if (currentState.status === "countdown") {
        const sec = Math.max(1, secondsLeft);
        const bigEl = stageEl.querySelector("#countdown-number");
        if (bigEl) bigEl.textContent = String(sec);
        if (sec !== lastCountdownSec) {
          lastCountdownSec = sec;
          audioManager.playSfx("sfx_countdown_tick", `${matchId}:cd:${sec}`);
        }
        topBarFillEl.style.transform = `scaleX(${ratio.toFixed(4)})`;
      } else if (currentState.status === "question_active") {
        const numEl = hudEl.querySelector("#duel-timer-num");
        if (numEl) {
          numEl.textContent = String(secondsLeft);
          numEl.classList.toggle("is-urgent", secondsLeft <= 4);
        }
        topBarFillEl.style.transform = `scaleX(${ratio.toFixed(4)})`;
      }
    },
  });
  countdownLoop.start();

  leaveBtn.addEventListener("click", () => {
    const isPractice = currentState?.mode === "practice";
    showConfirmDialog({
      title: isPractice ? "End practice?" : "Leave match?",
      message: isPractice
        ? "Ending practice early cancels this session without saving results."
        : "Leaving mid-match forfeits the duel and awards 0 category XP.",
      confirmLabel: isPractice ? "End practice" : "Forfeit & leave",
      cancelLabel: "Keep playing",
      confirmVariant: "qu-btn-danger",
      async onConfirm() {
        window.clearTimeout(pollTimer);
        if (pollController) pollController.abort();
        audioManager.stopMusic(200);
        try {
          await api.leaveMatch(matchId);
        } catch {
          // Proceed cleanly even if match already finalized.
        }
        if (!destroyed) {
          navigate(`/results/${encodeURIComponent(matchId)}`, { replace: true });
        }
      },
    });
  });

  function ensureHudMounted(state) {
    if (!hudEl.hidden) return;
    const isSolo = state.mode === "practice" || !state.opponent;
    hudEl.hidden = false;
    hudEl.classList.toggle("duel-hud--solo", isSolo);

    const me = state.me;
    const opp = state.opponent;

    hudEl.innerHTML = `
      <div class="duel-player-hud">
        ${renderAvatarBadge(me.avatar_id, "md")}
        <div class="duel-hud-meta">
          <div class="duel-hud-name">${escapeHtml(me.nickname)}</div>
          <div class="duel-hud-score-line duel-hud-score-line--left">
            <span id="my-score-val">0</span>
            <span class="duel-hud-bonus" id="my-score-pop"></span>
          </div>
        </div>
      </div>

      <div class="duel-time-center" aria-label="Round timer">
        <span class="duel-time-label">TIME LEFT</span>
        <span class="duel-time-num" id="duel-timer-num">15</span>
      </div>

      ${
        isSolo
          ? ""
          : `
        <div class="duel-player-hud duel-player-hud--right">
          <div class="duel-hud-meta">
            <div class="duel-hud-name">${escapeHtml(opp.nickname)}</div>
            <div class="duel-hud-score-line duel-hud-score-line--right">
              <span class="duel-hud-bonus" id="opp-score-pop"></span>
              <span id="opp-score-val">0</span>
            </div>
          </div>
          ${renderAvatarBadge(opp.avatar_id, "md")}
        </div>`
      }
    `;
  }

  function updateHudAndEdgeBars(state) {
    ensureHudMounted(state);
    const myEl = hudEl.querySelector("#my-score-val");
    const oppEl = hudEl.querySelector("#opp-score-val");
    const myPop = hudEl.querySelector("#my-score-pop");
    const oppPop = hudEl.querySelector("#opp-score-pop");

    const nextMy = state.me.score;
    const nextOpp = state.opponent ? state.opponent.score : 0;

    if (state.status === "reveal" && state.reveal) {
      const myDelta = state.reveal.my_points_awarded || 0;
      const oppDelta = state.reveal.opponent_points_awarded || 0;
      const prevMy = Math.max(0, nextMy - myDelta);
      const prevOpp = Math.max(0, nextOpp - oppDelta);

      if (myEl) myEl.textContent = String(prevMy);
      if (myPop) myPop.textContent = myDelta > 0 ? `+${myDelta}` : "";
      if (oppEl) oppEl.textContent = String(prevOpp);
      if (oppPop) oppPop.textContent = oppDelta > 0 ? `+${oppDelta}` : "";

      displayedMyScore = nextMy;
      displayedOppScore = nextOpp;
    } else {
      if (myPop) myPop.textContent = "";
      if (oppPop) oppPop.textContent = "";
      if (nextMy !== displayedMyScore) {
        animateScoreNumber(myEl, displayedMyScore, nextMy);
        displayedMyScore = nextMy;
      }
      if (state.opponent && oppEl && nextOpp !== displayedOppScore) {
        animateScoreNumber(oppEl, displayedOppScore, nextOpp);
        displayedOppScore = nextOpp;
      }
    }

    const myPct = Math.min(100, Math.round((nextMy / MAX_POSSIBLE_SCORE) * 100));
    edgeLeftEl.style.height = `${myPct}%`;
    if (state.opponent) {
      const oppPct = Math.min(100, Math.round((nextOpp / MAX_POSSIBLE_SCORE) * 100));
      edgeRightEl.style.height = `${oppPct}%`;
    } else {
      edgeRightEl.style.height = "0%";
    }
  }

  function mountQuestionMarkup(state) {
    const q = state.round.question;
    const enterClass = prefersReducedMotion() ? "" : "question-enter";
    const mediaHtml = q.image_url
      ? `<img src="${escapeHtml(q.image_url)}" alt="" class="duel-question-media" />`
      : "";

    stageEl.innerHTML = `
      <div class="duel-stage-body ${enterClass}">
        <div class="duel-question-area">
          <h1 class="duel-question-prompt">${escapeHtml(q.prompt)}</h1>
          ${mediaHtml}
        </div>

        <div class="stack-sm">
          <div class="duel-answers-grid" role="group" aria-label="Answer choices">
            ${q.options
              .map(
                (opt, idx) => `
                <button type="button" class="duel-answer-btn" data-opt-index="${idx}">
                  <span class="pick-notch pick-notch--left" data-notch-left="${idx}" hidden></span>
                  <span>${escapeHtml(opt)}</span>
                  <span class="pick-notch pick-notch--right" data-notch-right="${idx}" hidden></span>
                </button>`
              )
              .join("")}
          </div>

          <div class="duel-footer-status">
            <span id="duel-my-status">Select an answer (or press 1–4)</span>
            <span id="duel-opp-status"></span>
          </div>

          <div id="duel-reveal-explanation" class="duel-reveal-note" hidden></div>
        </div>
      </div>
    `;

    for (const btn of stageEl.querySelectorAll("[data-opt-index]")) {
      btn.addEventListener("click", () => {
        audioManager.unlock();
        const idx = Number(btn.getAttribute("data-opt-index"));
        handleSelectOption(idx);
      });
    }
  }

  function patchQuestionInteractiveState(state) {
    const r = state.round;
    const locked = Boolean(r.my_answer_locked);
    const chosen = locked
      ? r.my_selected_option
      : sendingRound === state.current_round
      ? pendingOption
      : null;
    const isSending = !locked && sendingRound === state.current_round;
    const reveal = state.status === "reveal" ? state.reveal : null;

    const buttons = Array.from(stageEl.querySelectorAll("[data-opt-index]"));
    for (const btn of buttons) {
      const idx = Number(btn.getAttribute("data-opt-index"));
      const leftNotch = btn.querySelector(`[data-notch-left="${idx}"]`);
      const rightNotch = btn.querySelector(`[data-notch-right="${idx}"]`);
      const isSelected = chosen === idx;

      btn.classList.remove("is-selected", "is-correct", "is-wrong");

      if (reveal) {
        btn.disabled = true;
        if (idx === reveal.correct_option) {
          btn.classList.add("is-correct");
        } else if (isSelected && !reveal.my_is_correct) {
          btn.classList.add("is-wrong");
        }
        if (leftNotch) leftNotch.hidden = r.my_selected_option !== idx;
        if (rightNotch) {
          rightNotch.hidden = !state.opponent || reveal.opponent_selected_option !== idx;
        }
      } else {
        btn.disabled = locked || isSending;
        if (isSelected) {
          btn.classList.add("is-selected");
        }
        if (leftNotch) leftNotch.hidden = true;
        if (rightNotch) rightNotch.hidden = true;
      }
    }

    const myStatusEl = stageEl.querySelector("#duel-my-status");
    const oppStatusEl = stageEl.querySelector("#duel-opp-status");
    const explEl = stageEl.querySelector("#duel-reveal-explanation");

    if (reveal) {
      if (r.my_selected_option === null) {
        myStatusEl.textContent = "Time expired · 0 pts";
      } else if (reveal.my_is_correct) {
        myStatusEl.textContent = `Correct · +${reveal.my_points_awarded} pts`;
      } else {
        myStatusEl.textContent = "Incorrect · 0 pts";
      }

      if (state.opponent) {
        if (reveal.opponent_selected_option === null) {
          oppStatusEl.textContent = `${state.opponent.nickname}: no answer`;
        } else if (reveal.opponent_is_correct) {
          oppStatusEl.textContent = `${state.opponent.nickname}: +${reveal.opponent_points_awarded} pts`;
        } else {
          oppStatusEl.textContent = `${state.opponent.nickname}: 0 pts`;
        }
      } else {
        oppStatusEl.textContent = "Practice";
      }

      if (reveal.explanation) {
        explEl.textContent = reveal.explanation;
        explEl.hidden = false;
      }
    } else {
      if (isSending) {
        myStatusEl.textContent = "Sending answer...";
      } else if (locked) {
        myStatusEl.textContent =
          state.opponent && !r.opponent_answered
            ? "Answer locked · Waiting for opponent"
            : "Answer locked";
      } else {
        myStatusEl.textContent = "Select an answer (or press 1–4)";
      }

      if (state.opponent) {
        oppStatusEl.textContent = r.opponent_answered
          ? `${state.opponent.nickname} answered`
          : `${state.opponent.nickname} thinking...`;
      } else {
        oppStatusEl.textContent = "Solo practice (unranked)";
      }
      explEl.hidden = true;
    }
  }

  async function handleSelectOption(optionIdx) {
    if (!currentState || currentState.status !== "question_active") return;
    if (currentState.round.my_answer_locked) return;
    if (sendingRound === currentState.current_round) return;

    const roundNumber = currentState.current_round;
    pendingOption = optionIdx;
    sendingRound = roundNumber;
    patchQuestionInteractiveState(currentState);

    const requestId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random()}`;

    try {
      const updated = await api.submitAnswer(
        matchId,
        roundNumber,
        optionIdx,
        requestId
      );
      if (destroyed) return;
      sendingRound = null;
      pendingOption = null;
      networkErrorMsg = "";
      consecutiveFailures = 0;
      // Neutral acceptance audio only after server confirmation; zero correctness cue.
      audioManager.playSfx("sfx_answer_lock", `${matchId}:r${roundNumber}:lock`);
      applyState(updated);
    } catch (err) {
      if (destroyed) return;
      sendingRound = null;
      if (err.isNetwork) {
        networkErrorMsg = "Connection interrupted while sending answer. Reconnecting...";
        renderNetworkBanner();
      } else {
        pendingOption = null;
        networkErrorMsg = err.message || "Answer could not be submitted.";
        renderNetworkBanner();
        patchQuestionInteractiveState(currentState);
      }
    }
  }

  function onKeyDown(evt) {
    if (document.querySelector(".modal-backdrop")) return;
    if (!currentState || currentState.status !== "question_active") return;
    if (evt.target && ["INPUT", "TEXTAREA", "SELECT"].includes(evt.target.tagName)) return;
    if (["1", "2", "3", "4"].includes(evt.key)) {
      evt.preventDefault();
      audioManager.unlock();
      handleSelectOption(Number(evt.key) - 1);
    }
  }
  document.addEventListener("keydown", onKeyDown);

  function renderNetworkBanner() {
    if (networkErrorMsg) {
      netBannerEl.textContent = networkErrorMsg;
      netBannerEl.hidden = false;
    } else {
      netBannerEl.hidden = true;
    }
  }

  function applyState(state) {
    if (destroyed) return;
    if (typeof state.state_version === "number" && state.state_version < latestVersion) {
      return;
    }
    latestVersion = state.state_version;
    currentState = state;
    syncServerClock(state.server_time_ms);

    if (state.status === "finished" || state.status === "canceled") {
      countdownLoop.stop();
      window.clearTimeout(pollTimer);
      navigate(`/results/${encodeURIComponent(matchId)}`, { replace: true });
      return;
    }

    const musicCue = state.mode === "practice" ? "music_singleplayer" : "music_battle";
    audioManager.playMusic(musicCue, `${matchId}:music_start`);

    const roundLabel =
      state.status === "countdown"
        ? "Get Ready"
        : `Round ${state.current_round}/${state.total_rounds}`;
    topicTagEl.textContent =
      state.mode === "practice"
        ? `${state.topic.name} · Practice · ${roundLabel}`
        : `${state.topic.name} · ${roundLabel}`;

    updateHudAndEdgeBars(state);

    if (state.status === "reveal") {
      const timerNum = hudEl.querySelector("#duel-timer-num");
      if (timerNum) {
        timerNum.textContent = "0";
        timerNum.classList.remove("is-urgent");
      }
      topBarFillEl.style.transform = "scaleX(0)";
    }

    if (state.opponent && state.opponent.connection_state === "reconnecting") {
      oppBannerEl.textContent = `${state.opponent.nickname} is reconnecting...`;
      oppBannerEl.hidden = false;
    } else {
      oppBannerEl.hidden = true;
    }
    renderNetworkBanner();

    const phaseKey = `${state.status}:${state.current_round}`;

    if (state.status === "countdown") {
      if (renderedPhaseKey !== phaseKey) {
        renderedPhaseKey = phaseKey;
        const oppText = state.opponent
          ? `${escapeHtml(state.me.nickname)} vs ${escapeHtml(state.opponent.nickname)}`
          : "Solo Practice (Unranked)";
        stageEl.innerHTML = `
          <div class="duel-countdown-box portrait-pop">
            <p style="margin:0; font-weight:700; color:#D2D7DF;">${oppText}</p>
            <div class="duel-countdown-num" id="countdown-number">3</div>
            <p style="margin:0; color:#9FA5B0;">Question 1 of ${state.total_rounds} coming up</p>
          </div>
        `;
        announceSR("Match starting in 3 seconds.");
      }
      return;
    }

    const needsQuestionMount =
      !stageEl.querySelector(".duel-answers-grid") ||
      renderedPhaseKey.split(":")[1] !== String(state.current_round);

    if (needsQuestionMount) {
      pendingOption = null;
      sendingRound = null;
      mountQuestionMarkup(state);
      announceSR(`Question ${state.current_round} of ${state.total_rounds}: ${state.round.question.prompt}`);
    } else if (renderedPhaseKey !== phaseKey && state.status === "reveal" && state.reveal) {
      const rev = state.reveal;
      const evKey = `${matchId}:r${state.current_round}:reveal`;
      if (state.round.my_selected_option === null) {
        audioManager.playSfx("sfx_time_up", evKey);
        announceSR("Time expired.");
      } else if (rev.my_is_correct) {
        audioManager.playSfx("sfx_correct", evKey);
        announceSR(`Correct! Plus ${rev.my_points_awarded} points.`);
      } else {
        audioManager.playSfx("sfx_wrong", evKey);
        announceSR("Incorrect.");
      }
    }
    renderedPhaseKey = phaseKey;
    patchQuestionInteractiveState(state);
  }

  async function pollOnce() {
    if (destroyed) return;
    if (pollController) pollController.abort();
    pollController = new AbortController();

    try {
      const state = await api.getMatchState(matchId, { signal: pollController.signal });
      if (destroyed) return;
      consecutiveFailures = 0;
      networkErrorMsg = "";
      applyState(state);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (err.status === 404 || err.status === 403) {
        countdownLoop.stop();
        audioManager.stopMusic(200);
        stageEl.innerHTML = `
          <div class="duel-countdown-box">
            <h1 style="margin:0; font-size:1.4rem;">Match unavailable</h1>
            <p style="color:#9FA5B0; margin:0;">${escapeHtml(err.message)}</p>
            <button type="button" class="qu-btn qu-btn-coral" id="duel-err-home">Back to topics</button>
          </div>
        `;
        stageEl.querySelector("#duel-err-home").addEventListener("click", () => navigate("/", { replace: true }));
        return;
      }
      consecutiveFailures += 1;
      networkErrorMsg = "Reconnecting to server... match timer continues on the server.";
      renderNetworkBanner();
    }

    if (!destroyed && (!currentState || !["finished", "canceled"].includes(currentState.status))) {
      const interval = consecutiveFailures > 2 ? 1200 : getState().pollIntervalMs || 750;
      pollTimer = window.setTimeout(pollOnce, interval);
    }
  }

  pollOnce();

  return {
    destroy() {
      destroyed = true;
      countdownLoop.stop();
      window.clearTimeout(pollTimer);
      if (pollController) pollController.abort();
      document.removeEventListener("keydown", onKeyDown);
      audioManager.stopMusic(250);
    },
  };
}
