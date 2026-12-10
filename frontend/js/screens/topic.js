/** Classic QuizUp dark charcoal Topic header + Play/Friend/Practice actions and genuine tier progress. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { topicIcon, topicTileColor, uiIcon } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState, setState } from "../store.js";

export function renderTopicScreen(topicId) {
  const findTopic = () => getState().topics.find((t) => t.topic_id === topicId) || null;
  const initialTopic = findTopic();

  updateChrome({
    mode: "browse",
    activeNav: "explore",
    showNav: true,
    headerTitle: initialTopic ? initialTopic.topic_name : "Topic",
  });

  const main = document.getElementById("main-view");
  const controller = new AbortController();
  let showFriendJoin = false;
  let busy = false;
  let errorMsg = "";
  let conflictMatchId = null;

  function render() {
    const topic = findTopic();
    if (!topic) {
      main.innerHTML = `
        <div class="narrow-container view-enter">
          <div class="panel-card stack-md">
            <h1 class="section-heading">Topic not found</h1>
            <p class="inline-note">That trivia category does not exist.</p>
            <button type="button" class="qu-btn qu-btn-coral" id="back-explore">Back to Topics</button>
          </div>
        </div>
      `;
      main.querySelector("#back-explore").addEventListener("click", () => navigate("/"));
      return;
    }

    const tier = topic.tier;
    const tileColor = topicTileColor(topic.topic_id, topic.accent);
    const nextText =
      tier.next_xp === null
        ? "Top tier reached"
        : `${tier.xp_to_next} XP to ${tier.min_xp === 0 ? "Silver" : tier.min_xp === 100 ? "Gold" : "Platinum"}`;

    main.innerHTML = `
      <div class="view-enter">
        <section class="charcoal-hero" style="--topic-accent: ${escapeHtml(tileColor)};">
          <div class="charcoal-hero-inner">
            <a href="/" id="topic-back" style="display:inline-flex; align-items:center; gap:6px; color:#D4D8DF; font-weight:700; min-height:40px;">
              ${uiIcon("back")}
              <span>All Topics</span>
            </a>

            <div style="text-align:center; margin: 4px 0 12px;">
              <h1 style="margin:0 0 4px; font-size:1.5rem; font-weight:800; color:#FFFFFF;">${escapeHtml(topic.topic_name)}</h1>
              <p style="margin:0; font-size:0.92rem; color:#D2D6DC;">${escapeHtml(topic.description)}</p>
            </div>

            <div class="topic-hero-layout">
              <div class="topic-hero-icon">${topicIcon(topic.topic_id)}</div>

              <div class="topic-action-pills">
                <button type="button" class="topic-pill-btn topic-pill-btn--play" id="btn-play-random" ${busy ? "disabled" : ""}>
                  ${uiIcon("boltSolid")}
                  <span>Play</span>
                </button>
                <button type="button" class="topic-pill-btn topic-pill-btn--light" id="btn-friend-toggle" ${busy ? "disabled" : ""}>
                  <span>Challenge a Friend</span>
                </button>
                <button type="button" class="topic-pill-btn topic-pill-btn--muted" id="btn-practice-solo" ${busy ? "disabled" : ""}>
                  <span>Practice Solo (0 XP)</span>
                </button>
              </div>
            </div>

            <div class="charcoal-progress-wrap">
              <div style="display:flex; justify-content:space-between; align-items:baseline; gap:8px; margin-bottom:6px; font-size:0.88rem;">
                <strong>${escapeHtml(tier.name)} Tier · ${topic.xp} XP</strong>
                <span style="color:#D2D6DC;">${escapeHtml(nextText)}</span>
              </div>
              <div class="progress-bar-track" aria-label="Tier progress">
                <div class="progress-bar-fill" style="width:${tier.progress_pct}%;"></div>
              </div>
              ${
                topic.completed_matches > 0
                  ? `<div style="margin-top:8px; font-size:0.84rem; color:#D2D6DC;">${topic.wins}W · ${topic.losses}L · ${topic.draws}D in completed duels</div>`
                  : `<div style="margin-top:8px; font-size:0.84rem; color:#D2D6DC;">Complete your first duel to enter ${escapeHtml(topic.topic_name)} rankings.</div>`
              }
            </div>
          </div>
        </section>

        <div class="narrow-container stack-md">
          ${
            errorMsg
              ? `<div class="field-error" role="alert">
                   ${escapeHtml(errorMsg)}
                   ${
                     conflictMatchId
                       ? `<div style="margin-top:8px;"><button type="button" class="qu-btn qu-btn-secondary" id="goto-conflict-match">Return to active match</button></div>`
                       : ""
                   }
                 </div>`
              : ""
          }

          ${
            showFriendJoin
              ? `
              <section class="panel-card stack-md" aria-label="Friend duel options">
                <div>
                  <h2 style="margin:0 0 4px; font-size:1.15rem; font-weight:800;">Friend Challenge</h2>
                  <p class="inline-note">Create a private room code or join a friend's room.</p>
                </div>

                <button type="button" class="qu-btn qu-btn-coral qu-btn-full" id="btn-create-room" ${busy ? "disabled" : ""}>
                  Create Friend Room
                </button>

                <form id="join-room-form" class="stack-sm" novalidate style="padding-top:10px; border-top:1px solid var(--border-light);">
                  <label for="join-code-input" class="field-label">Or enter 6-character room code</label>
                  <div class="join-code-row">
                    <input
                      id="join-code-input"
                      type="text"
                      maxlength="6"
                      class="text-input join-code-input"
                      placeholder="ABC123"
                      autocomplete="off"
                    />
                    <button type="submit" class="qu-btn qu-btn-secondary" ${busy ? "disabled" : ""}>Join Room</button>
                  </div>
                </form>
              </section>`
              : `
              <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <span class="inline-note">7 questions · 15s per round · Server-scored</span>
                <button type="button" class="qu-btn qu-btn-secondary" id="btn-view-topic-rankings" style="min-height:44px; padding:8px 14px;">
                  Topic Rankings
                </button>
              </div>`
          }
        </div>
      </div>
    `;

    main.querySelector("#topic-back").addEventListener("click", (evt) => {
      evt.preventDefault();
      navigate("/");
    });

    const conflictBtn = main.querySelector("#goto-conflict-match");
    if (conflictBtn) {
      conflictBtn.addEventListener("click", () => {
        navigate(`/match/${encodeURIComponent(conflictMatchId)}`);
      });
    }

    main.querySelector("#btn-play-random").addEventListener("click", async () => {
      if (busy) return;
      audioManager.unlock();
      audioManager.playSfx("sfx_ui_tap");
      busy = true;
      errorMsg = "";
      conflictMatchId = null;
      render();
      try {
        const res = await api.joinQueue(topicId);
        if (res.status === "matched") {
          audioManager.playSfx("sfx_match_found", `${res.match_id}:found`);
          navigate(`/match/${encodeURIComponent(res.match_id)}`);
        } else {
          navigate(`/queue/${encodeURIComponent(topicId)}`);
        }
      } catch (err) {
        errorMsg = err.message || "Could not join queue.";
        conflictMatchId = err.details?.active_match_id || null;
        announceSR(errorMsg);
        busy = false;
        render();
      }
    });

    main.querySelector("#btn-friend-toggle").addEventListener("click", () => {
      audioManager.unlock();
      showFriendJoin = !showFriendJoin;
      errorMsg = "";
      render();
    });

    main.querySelector("#btn-practice-solo").addEventListener("click", async () => {
      if (busy) return;
      audioManager.unlock();
      audioManager.playSfx("sfx_ui_tap");
      busy = true;
      errorMsg = "";
      conflictMatchId = null;
      render();
      try {
        const match = await api.startPractice(topicId);
        navigate(`/match/${encodeURIComponent(match.match_id)}`);
      } catch (err) {
        errorMsg = err.message || "Could not start practice.";
        conflictMatchId = err.details?.active_match_id || null;
        announceSR(errorMsg);
        busy = false;
        render();
      }
    });

    const rankBtn = main.querySelector("#btn-view-topic-rankings");
    if (rankBtn) {
      rankBtn.addEventListener("click", () => {
        navigate(`/rankings/${encodeURIComponent(topicId)}`);
      });
    }

    const createRoomBtn = main.querySelector("#btn-create-room");
    if (createRoomBtn) {
      createRoomBtn.addEventListener("click", async () => {
        if (busy) return;
        audioManager.unlock();
        busy = true;
        errorMsg = "";
        conflictMatchId = null;
        render();
        try {
          const room = await api.createRoom(topicId);
          navigate(`/room/${encodeURIComponent(room.code)}`);
        } catch (err) {
          errorMsg = err.message || "Could not create room.";
          conflictMatchId = err.details?.active_match_id || null;
          busy = false;
          render();
        }
      });
    }

    const joinForm = main.querySelector("#join-room-form");
    if (joinForm) {
      joinForm.addEventListener("submit", async (evt) => {
        evt.preventDefault();
        if (busy) return;
        audioManager.unlock();
        const code = (main.querySelector("#join-code-input").value || "").trim().toUpperCase();
        if (code.length !== 6) {
          errorMsg = "Enter a 6-character room code.";
          render();
          main.querySelector("#join-code-input")?.focus();
          return;
        }
        busy = true;
        errorMsg = "";
        conflictMatchId = null;
        render();
        try {
          await api.joinRoom(code);
          navigate(`/room/${encodeURIComponent(code)}`);
        } catch (err) {
          errorMsg = err.message || "Could not join room.";
          conflictMatchId = err.details?.active_match_id || null;
          busy = false;
          render();
        }
      });
    }
  }

  render();

  api
    .getTopics({ signal: controller.signal })
    .then((data) => {
      if (controller.signal.aborted) return;
      setState({ topics: data.topics, server_time_ms: data.server_time_ms });
      render();
    })
    .catch(() => {});

  return {
    destroy() {
      controller.abort();
    },
  };
}
