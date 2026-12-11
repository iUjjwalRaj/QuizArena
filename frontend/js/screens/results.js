/** Classic QuizUp 2.0 Results stage (YOU WIN!, ringed portraits, lightning bolt, mutual Rematch consent, View Results). */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { avatarIcon, uiIcon } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState, setState } from "../store.js";

export function renderResultsScreen(matchId) {
  updateChrome({ mode: "results", activeNav: "explore", showNav: false });

  const main = document.getElementById("main-view");
  let destroyed = false;
  let pollTimer = 0;
  let rematchTimer = 0;
  let controller = null;
  let rematchController = null;

  let currentResults = null;
  let rematchState = null;
  let showDetails = false;
  let rematchBusy = false;
  let anotherBusy = false;
  let actionError = "";
  let summaryEntered = false;

  main.innerHTML = `
    <div class="results-stage view-enter">
      <p style="color:#9FA5B0; margin-top:48px;">Loading match results...</p>
    </div>
  `;

  function outcomeMeta(res) {
    if (res.pending) {
      return {
        heading: "WAITING...",
        headingClass: "results-outcome-heading--draw",
        line: "Confirming final match outcome with server.",
        musicCue: null,
        myRing: "neutral",
        oppRing: "neutral",
      };
    }
    if (res.status === "canceled") {
      const msg =
        res.end_reason === "server_restart"
          ? "Server restarted during match. 0 XP awarded."
          : res.end_reason === "both_absent"
          ? "Both players disconnected. 0 XP awarded."
          : "Match canceled. 0 XP awarded.";
      return {
        heading: "CANCELED",
        headingClass: "results-outcome-heading--draw",
        line: msg,
        musicCue: "music_draw",
        myRing: "neutral",
        oppRing: "neutral",
      };
    }
    if (res.mode === "practice") {
      return {
        heading: "PRACTICE",
        headingClass: "results-outcome-heading--practice",
        line: "Solo practice is unranked and awards 0 category XP.",
        musicCue: "music_draw",
        myRing: "green",
        oppRing: "neutral",
      };
    }

    const r = res.me?.result;
    if (r === "win") {
      return {
        heading: "YOU WIN!",
        headingClass: "results-outcome-heading--win",
        line: `+${res.me.xp_earned} ${res.topic.name} XP earned.`,
        musicCue: "music_win",
        myRing: "green",
        oppRing: "red",
      };
    }
    if (r === "loss") {
      return {
        heading: "YOU LOSE",
        headingClass: "results-outcome-heading--loss",
        line: `+${res.me.xp_earned} ${res.topic.name} XP earned.`,
        musicCue: "music_loss",
        myRing: "red",
        oppRing: "green",
      };
    }
    if (r === "draw") {
      return {
        heading: "DRAW",
        headingClass: "results-outcome-heading--draw",
        line: `Even match · +${res.me.xp_earned} ${res.topic.name} XP earned.`,
        musicCue: "music_draw",
        myRing: "green",
        oppRing: "green",
      };
    }
    if (r === "forfeit_win") {
      return {
        heading: "OPPONENT LEFT",
        headingClass: "results-outcome-heading--win",
        line:
          res.end_reason === "leave"
            ? "Opponent left the match early. Forfeits award 0 XP."
            : "Opponent timed out of reconnect grace. Forfeits award 0 XP.",
        musicCue: "music_win",
        myRing: "green",
        oppRing: "red",
      };
    }
    return {
      heading: "FORFEIT",
      headingClass: "results-outcome-heading--loss",
      line:
        res.end_reason === "leave"
          ? "You left the match early. Forfeits award 0 XP."
          : "Reconnect grace period expired. Forfeits award 0 XP.",
      musicCue: "music_loss",
      myRing: "red",
      oppRing: "green",
    };
  }

  function renderDetailView(res) {
    updateChrome({ mode: "browse", activeNav: "explore", showNav: false, headerTitle: "Match Results" });
    const prog = res.topic_progress;
    const tier = prog.tier;
    const xpEarned = res.me?.xp_earned || 0;

    main.innerHTML = `
      <div class="results-detail-shell view-enter">
        <div class="narrow-container stack-lg">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
            <button type="button" class="qu-btn qu-btn-secondary" id="detail-back-summary" style="min-height:44px; padding:8px 14px;">
              ${uiIcon("back")}<span>Back to summary</span>
            </button>
            <button type="button" class="qu-btn qu-btn-ghost" id="detail-back-topics" style="min-height:44px; padding:8px 14px;">
              Topics
            </button>
          </div>

          <section class="panel-card stack-md">
            <div>
              <p class="inline-note" style="font-weight:700;">${escapeHtml(res.topic.name)}${res.mode === "practice" ? " · Practice" : ""}</p>
              <h1 style="margin:4px 0 6px; font-size:1.55rem; font-weight:800;">Category Progress</h1>
              <p class="inline-note">Earned this match: <strong>+${xpEarned} XP</strong></p>
            </div>

            <div class="stack-sm">
              <div style="display:flex; justify-content:space-between; align-items:baseline;">
                <strong>${escapeHtml(tier.name)} · ${prog.xp} XP</strong>
                <span class="inline-note">${tier.next_xp === null ? "Top tier reached" : `${tier.xp_to_next} XP to next tier`}</span>
              </div>
              <div class="progress-bar-track progress-bar-track--light">
                <div class="progress-bar-fill" style="width:${tier.progress_pct}%;"></div>
              </div>
            </div>
          </section>

          <section class="stack-md" aria-labelledby="review-heading">
            <h2 id="review-heading" class="section-heading">Answer Review</h2>
            <div class="stack-sm">
              ${res.review
                .map((item) => {
                  const myOptText =
                    item.my_selected_option === null
                      ? "No answer"
                      : item.options[item.my_selected_option];
                  const correctText = item.options[item.correct_option];
                  const badge = item.my_is_correct
                    ? `<span class="badge-ok">${uiIcon("check")} +${item.my_points_awarded}</span>`
                    : `<span class="badge-bad">${uiIcon("cross")} 0</span>`;

                  return `
                    <details class="review-item">
                      <summary class="review-summary">
                        <span>Q${item.round_number}. ${escapeHtml(item.prompt)}</span>
                        ${badge}
                      </summary>
                      <div class="review-body stack-sm">
                        <div><strong>Your answer:</strong> ${escapeHtml(myOptText)}</div>
                        <div><strong>Correct answer:</strong> ${escapeHtml(correctText)}</div>
                        <div>${escapeHtml(item.explanation)}</div>
                        <div class="inline-note" style="font-size:0.8rem;">Source: ${escapeHtml(item.source.label)} (${escapeHtml(item.source.reference)})</div>
                      </div>
                    </details>
                  `;
                })
                .join("")}
            </div>
          </section>
        </div>
      </div>
    `;

    main.querySelector("#detail-back-summary").addEventListener("click", () => {
      showDetails = false;
      renderSummary(currentResults);
    });
    main.querySelector("#detail-back-topics").addEventListener("click", () => {
      navigate("/");
    });
  }

  function renderRematchBannerHtml(res) {
    if (res.mode === "practice" || !res.opponent) return "";
    if (!rematchState) return "";

    if (rematchState.status === "pending") {
      if (rematchState.is_requester) {
        return `
          <div class="results-rematch-box" aria-live="polite">
            <div>Waiting for <strong>${escapeHtml(res.opponent.nickname)}</strong> to accept rematch...</div>
            <button type="button" class="qu-btn qu-btn-dark-ghost" id="cancel-rematch-btn" style="margin-top:8px; width:100%;">
              Cancel rematch request
            </button>
          </div>
        `;
      }
      return `
        <div class="results-rematch-box" aria-live="polite">
          <div><strong>${escapeHtml(res.opponent.nickname)}</strong> wants a rematch!</div>
          <div class="row-wrap" style="margin-top:8px;">
            <button type="button" class="qu-btn qu-btn-coral" id="accept-rematch-btn" style="flex:1; min-height:42px;">Accept</button>
            <button type="button" class="qu-btn qu-btn-dark-ghost" id="decline-rematch-btn" style="flex:1; min-height:42px;">Decline</button>
          </div>
        </div>
      `;
    }

    if (rematchState.status === "declined") {
      return `<div class="results-rematch-box">${escapeHtml(res.opponent.nickname)} declined the rematch.</div>`;
    }
    if (rematchState.status === "canceled") {
      return `<div class="results-rematch-box">${
        rematchState.opponent_unavailable
          ? `${escapeHtml(res.opponent.nickname)} entered another match.`
          : "Rematch request was canceled."
      }</div>`;
    }
    if (rematchState.status === "expired") {
      return `<div class="results-rematch-box">Rematch request expired.</div>`;
    }
    if (rematchState.opponent_unavailable) {
      return `<div class="results-rematch-box">${escapeHtml(res.opponent.nickname)} is now in another match.</div>`;
    }
    return "";
  }

  function renderSummary(res) {
    updateChrome({ mode: "results", activeNav: "explore", showNav: false });

    if (res.pending) {
      main.innerHTML = `
        <div class="results-stage view-enter">
          <p class="results-label">RESULTS</p>
          <p class="results-topic">${escapeHtml(res.topic.name)}</p>
          <h1 class="results-outcome-heading results-outcome-heading--draw">WAITING...</h1>
          <p class="results-outcome-line">Waiting for the server to finalize this match.</p>
          <div class="results-actions-stack">
            <button type="button" class="results-stack-btn results-stack-btn--rematch" id="res-return-match">Return to Match</button>
            <button type="button" class="results-stack-btn results-stack-btn--details" id="res-back-topics">Back to Topics</button>
          </div>
        </div>
      `;
      main.querySelector("#res-return-match").addEventListener("click", () => {
        navigate(`/match/${encodeURIComponent(matchId)}`, { replace: true });
      });
      main.querySelector("#res-back-topics").addEventListener("click", () => navigate("/"));
      pollTimer = window.setTimeout(loadResults, 900);
      return;
    }

    const meta = outcomeMeta(res);
    if (meta.musicCue) {
      audioManager.playOneShotMusic(meta.musicCue, `${matchId}:result_music:${res.me?.result || res.status}`);
    }
    if (res.tier_promoted === true) {
      audioManager.playSfx("sfx_tier_promotion", `${matchId}:tier_promotion`);
    }

    const me = res.me;
    const opp = res.opponent;
    const isSolo = res.mode === "practice" || !opp;
    const myProg = res.topic_progress;
    const oppProg = res.opponent_topic_progress;
    const muted = audioManager.getPrefs().muted;

    const myTierLine =
      res.mode === "practice"
        ? "Unranked practice"
        : `${myProg.tier.name} · ${myProg.xp} XP`;
    const oppTierLine = oppProg
      ? `${oppProg.tier.name} · ${oppProg.xp} XP`
      : "";

    let primaryLabel = isSolo ? "Practice Again" : "Rematch";
    let primaryDisabled = rematchBusy;
    if (!isSolo && rematchState?.status === "pending") {
      primaryLabel = rematchState.is_requester ? "Rematch Requested..." : "Accept Rematch";
      if (rematchState.is_requester) primaryDisabled = true;
    } else if (!isSolo && rematchState?.opponent_unavailable) {
      primaryLabel = "Opponent Busy";
      primaryDisabled = true;
    }

    const secondaryLabel = isSolo ? "Find Opponent" : "Another Opponent";
    const enterClass = summaryEntered ? "" : "view-enter";
    summaryEntered = true;

    main.innerHTML = `
      <div class="results-stage ${enterClass}">
        <div class="results-top-utility">
          <button type="button" class="duel-mini-btn" id="results-exit-topics">
            ${uiIcon("back")}<span>Topics</span>
          </button>
          <button type="button" class="duel-mini-btn" id="results-mute-btn" aria-label="${muted ? "Unmute audio" : "Mute audio"}">
            ${uiIcon(muted ? "soundOff" : "soundOn")}
          </button>
        </div>

        <p class="results-label">RESULTS</p>
        <p class="results-topic">${escapeHtml(res.topic.name)}</p>

        <h1 class="results-outcome-heading ${meta.headingClass}">${escapeHtml(meta.heading)}</h1>

        <div class="results-duel-row ${isSolo ? "results-duel-row--solo" : ""} portrait-pop">
          <span class="results-score-num results-score-num--${meta.myRing}">${me.score}</span>
          <div class="results-ring-wrap results-ring-wrap--${meta.myRing}">
            ${avatarIcon(me.avatar_id)}
          </div>
          ${
            isSolo
              ? ""
              : `
            <span class="results-bolt" aria-hidden="true">${uiIcon("boltSolid")}</span>
            <div class="results-ring-wrap results-ring-wrap--${meta.oppRing}">
              ${avatarIcon(opp.avatar_id)}
            </div>
            <span class="results-score-num results-score-num--${meta.oppRing}">${opp.score}</span>`
          }
        </div>

        <div class="results-names-row ${isSolo ? "results-names-row--solo" : ""}">
          <div class="results-player-col">
            <div class="results-player-name" style="color:${meta.myRing === "red" ? "var(--duel-red)" : "var(--duel-green)"};">
              ${escapeHtml(me.nickname)}
            </div>
            <div class="results-player-sub">${escapeHtml(myTierLine)}</div>
          </div>
          ${
            isSolo
              ? ""
              : `
            <div class="results-player-col">
              <div class="results-player-name" style="color:${meta.oppRing === "green" ? "var(--duel-green)" : "var(--duel-red)"};">
                ${escapeHtml(opp.nickname)}
              </div>
              <div class="results-player-sub">${escapeHtml(oppTierLine)}</div>
            </div>`
          }
        </div>

        <p class="results-outcome-line">${escapeHtml(meta.line)}</p>
        ${
          res.tier_promoted === true
            ? `<p style="margin:6px 0 0; font-weight:800; font-size:0.95rem; color:var(--duel-green);" role="status">Tier Promoted · ${escapeHtml(myProg.tier.name)}!</p>`
            : ""
        }

        ${renderRematchBannerHtml(res)}
        ${actionError ? `<div class="results-rematch-box" style="border-color:var(--duel-red);" role="alert">${escapeHtml(actionError)}</div>` : ""}

        <div class="results-actions-stack">
          <button type="button" class="results-stack-btn results-stack-btn--rematch" id="btn-rematch" ${primaryDisabled ? "disabled" : ""}>
            ${escapeHtml(primaryLabel)}
          </button>
          <button type="button" class="results-stack-btn results-stack-btn--another" id="btn-another" ${anotherBusy ? "disabled" : ""}>
            ${anotherBusy ? "Searching..." : escapeHtml(secondaryLabel)}
          </button>
          <button type="button" class="results-stack-btn results-stack-btn--details" id="btn-view-details">
            View Results
          </button>
        </div>
      </div>
    `;

    main.querySelector("#results-exit-topics").addEventListener("click", () => {
      audioManager.stopMusic(220);
      navigate("/");
    });

    main.querySelector("#results-mute-btn").addEventListener("click", () => {
      audioManager.unlock();
      audioManager.toggleMute();
      renderSummary(res);
    });

    main.querySelector("#btn-view-details").addEventListener("click", () => {
      audioManager.unlock();
      showDetails = true;
      renderDetailView(res);
    });

    main.querySelector("#btn-another").addEventListener("click", async () => {
      if (anotherBusy) return;
      audioManager.unlock();
      anotherBusy = true;
      actionError = "";
      renderSummary(res);
      try {
        // Cancel any pending rematch cleanly before joining another queue.
        if (!isSolo && rematchState?.status === "pending" && rematchState.is_requester) {
          await api.sendRematchAction(matchId, "cancel").catch(() => {});
        }
        const q = await api.joinQueue(res.topic.id);
        if (destroyed) return;
        audioManager.stopMusic(180);
        if (q.status === "matched") {
          navigate(`/match/${encodeURIComponent(q.match_id)}`, { replace: true });
        } else {
          navigate(`/queue/${encodeURIComponent(res.topic.id)}`, { replace: true });
        }
      } catch (err) {
        anotherBusy = false;
        actionError = err.message || "Could not start queue.";
        renderSummary(res);
      }
    });

    main.querySelector("#btn-rematch").addEventListener("click", async () => {
      if (rematchBusy) return;
      audioManager.unlock();
      rematchBusy = true;
      actionError = "";
      renderSummary(res);
      try {
        if (isSolo) {
          const prac = await api.startPractice(res.topic.id);
          if (destroyed) return;
          audioManager.stopMusic(180);
          navigate(`/match/${encodeURIComponent(prac.match_id)}`, { replace: true });
          return;
        }
        const action =
          rematchState?.status === "pending" && !rematchState.is_requester ? "accept" : "request";
        const resp = await api.sendRematchAction(matchId, action);
        if (destroyed) return;
        rematchState = resp.rematch;
        if (resp.match_id) {
          audioManager.stopMusic(180);
          audioManager.playSfx("sfx_match_found", `${resp.match_id}:found`);
          navigate(`/match/${encodeURIComponent(resp.match_id)}`, { replace: true });
          return;
        }
      } catch (err) {
        actionError = err.message || "Rematch request failed.";
        announceSR(actionError);
      } finally {
        rematchBusy = false;
        if (!destroyed && !showDetails) renderSummary(res);
      }
    });

    const acceptBtn = main.querySelector("#accept-rematch-btn");
    if (acceptBtn) {
      acceptBtn.addEventListener("click", () => main.querySelector("#btn-rematch").click());
    }
    const declineBtn = main.querySelector("#decline-rematch-btn");
    if (declineBtn) {
      declineBtn.addEventListener("click", async () => {
        try {
          const resp = await api.sendRematchAction(matchId, "decline");
          rematchState = resp.rematch;
          if (!destroyed && !showDetails) renderSummary(res);
        } catch {}
      });
    }
    const cancelRematchBtn = main.querySelector("#cancel-rematch-btn");
    if (cancelRematchBtn) {
      cancelRematchBtn.addEventListener("click", async () => {
        try {
          const resp = await api.sendRematchAction(matchId, "cancel");
          rematchState = resp.rematch;
          if (!destroyed && !showDetails) renderSummary(res);
        } catch {}
      });
    }
  }

  async function pollRematch() {
    if (destroyed || !currentResults || currentResults.mode === "practice" || currentResults.pending) {
      return;
    }
    if (rematchController) rematchController.abort();
    rematchController = new AbortController();
    try {
      const st = await api.getRematchState(matchId, { signal: rematchController.signal });
      if (destroyed) return;
      if (st.status === "accepted" && st.new_match_id) {
        audioManager.stopMusic(180);
        audioManager.playSfx("sfx_match_found", `${st.new_match_id}:found`);
        navigate(`/match/${encodeURIComponent(st.new_match_id)}`, { replace: true });
        return;
      }
      const changed = JSON.stringify(st) !== JSON.stringify(rematchState);
      rematchState = st;
      if (changed && !showDetails) {
        renderSummary(currentResults);
      }
    } catch {
      // Ignore transient poll errors on results screen.
    }
    if (!destroyed) {
      rematchTimer = window.setTimeout(pollRematch, getState().pollIntervalMs || 750);
    }
  }

  async function loadResults() {
    if (destroyed) return;
    if (controller) controller.abort();
    controller = new AbortController();

    try {
      const res = await api.getMatchResults(matchId, { signal: controller.signal });
      if (destroyed) return;
      currentResults = res;
      if (showDetails && !res.pending) {
        renderDetailView(res);
      } else {
        renderSummary(res);
      }
      if (!res.pending && res.mode !== "practice" && res.opponent) {
        pollRematch();
      }
      api
        .getTopics()
        .then((t) => {
          if (!destroyed) setState({ topics: t.topics });
        })
        .catch(() => {});
    } catch (err) {
      if (err && err.name === "AbortError") return;
      main.innerHTML = `
        <div class="results-stage view-enter">
          <h1 class="results-outcome-heading results-outcome-heading--draw">UNAVAILABLE</h1>
          <p class="results-outcome-line">${escapeHtml(err.message || "Could not load match results.")}</p>
          <div class="results-actions-stack">
            <button type="button" class="results-stack-btn results-stack-btn--details" id="res-home-btn">Back to Topics</button>
          </div>
        </div>
      `;
      main.querySelector("#res-home-btn").addEventListener("click", () => navigate("/"));
    }
  }

  loadResults();

  return {
    destroy() {
      destroyed = true;
      window.clearTimeout(pollTimer);
      window.clearTimeout(rematchTimer);
      if (controller) controller.abort();
      if (rematchController) rematchController.abort();
      audioManager.stopMusic(250);
    },
  };
}
