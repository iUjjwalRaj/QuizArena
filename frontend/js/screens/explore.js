/** Classic QuizUp Browse Topics screen with coral header and colorful rounded-square topic tiles. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { topicIcon, topicTileColor } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { escapeHtml, getState, setState } from "../store.js";

export function renderExploreScreen() {
  updateChrome({ mode: "browse", activeNav: "explore", showNav: true, headerTitle: "Browse Topics" });
  audioManager.setLoopingMusic("music_menu", "browse");

  const main = document.getElementById("main-view");
  const controller = new AbortController();

  function render() {
    const { topics, active } = getState();

    let resumeHtml = "";
    if (active?.active_match_id) {
      resumeHtml = `
        <div class="resume-banner" role="region" aria-label="Active match in progress">
          <div>
            <strong>Match in progress</strong>
            <div style="font-size:0.88rem; color:#D4D8DF;">You have an active round waiting.</div>
          </div>
          <button type="button" class="qu-btn qu-btn-coral" data-resume-match="${escapeHtml(active.active_match_id)}" style="min-height:44px; padding:8px 16px;">Rejoin Match</button>
        </div>
      `;
    } else if (active?.active_room_code) {
      resumeHtml = `
        <div class="resume-banner" role="region" aria-label="Friend room waiting">
          <div>
            <strong>Friend room ${escapeHtml(active.active_room_code)} is open</strong>
            <div style="font-size:0.88rem; color:#D4D8DF;">Return to your room or leave it.</div>
          </div>
          <button type="button" class="qu-btn qu-btn-coral" data-resume-room="${escapeHtml(active.active_room_code)}" style="min-height:44px; padding:8px 16px;">Open Room</button>
        </div>
      `;
    }

    main.innerHTML = `
      <div class="browse-container view-enter">
        ${resumeHtml}

        <div class="section-heading-row">
          <h1 class="section-heading">Pick a topic</h1>
          <span class="inline-note">6 topics</span>
        </div>

        <section class="topic-tiles-grid" aria-label="Topics">
          ${topics
            .map((topic) => {
              const tileColor = topicTileColor(topic.topic_id, topic.accent);
              return `
                <button
                  type="button"
                  class="topic-tile-btn"
                  data-topic-id="${escapeHtml(topic.topic_id)}"
                  style="--topic-accent: ${escapeHtml(tileColor)};"
                >
                  <span class="topic-tile-square">${topicIcon(topic.topic_id)}</span>
                  <span class="topic-tile-title">${escapeHtml(topic.topic_name)}</span>
                  <span class="topic-tile-sub">${escapeHtml(topic.progress_line)}</span>
                </button>
              `;
            })
            .join("")}
        </section>
      </div>
    `;

    const resumeMatchBtn = main.querySelector("[data-resume-match]");
    if (resumeMatchBtn) {
      resumeMatchBtn.addEventListener("click", () => {
        audioManager.unlock();
        navigate(`/match/${encodeURIComponent(resumeMatchBtn.getAttribute("data-resume-match"))}`);
      });
    }

    const resumeRoomBtn = main.querySelector("[data-resume-room]");
    if (resumeRoomBtn) {
      resumeRoomBtn.addEventListener("click", () => {
        audioManager.unlock();
        navigate(`/room/${encodeURIComponent(resumeRoomBtn.getAttribute("data-resume-room"))}`);
      });
    }

    for (const card of main.querySelectorAll("[data-topic-id]")) {
      card.addEventListener("click", () => {
        audioManager.unlock();
        navigate(`/topic/${encodeURIComponent(card.getAttribute("data-topic-id"))}`);
      });
    }
  }

  render();

  api
    .getSession({ signal: controller.signal })
    .then((session) => {
      if (controller.signal.aborted) return;
      setState({
        player: session.player,
        topics: session.topics,
        summary: session.summary,
        active: session.active,
        server_time_ms: session.server_time_ms,
      });
      render();
    })
    .catch(() => {});

  return {
    destroy() {
      controller.abort();
    },
  };
}
