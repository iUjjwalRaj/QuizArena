/** Category leaderboards screen in the classic coral-header / white-surface family. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { renderAvatarBadge } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { escapeHtml, getState } from "../store.js";

export function renderRankingsScreen(initialTopicId = null) {
  updateChrome({ mode: "browse", activeNav: "rankings", showNav: true, headerTitle: "Rankings" });
  audioManager.setLoopingMusic("music_menu", "browse");

  const main = document.getElementById("main-view");
  const topics = getState().topics;
  let selectedTopicId =
    topics.some((t) => t.topic_id === initialTopicId)
      ? initialTopicId
      : topics[0]?.topic_id || "computer-science";

  let destroyed = false;
  let controller = null;

  function renderTabs() {
    return `
      <div class="topic-tabs" role="tablist" aria-label="Topic leaderboards">
        ${getState()
          .topics.map(
            (t) => `
            <button
              type="button"
              role="tab"
              class="topic-tab"
              data-rank-topic="${escapeHtml(t.topic_id)}"
              aria-selected="${t.topic_id === selectedTopicId ? "true" : "false"}"
            >
              ${escapeHtml(t.topic_name)}
            </button>`
          )
          .join("")}
      </div>
    `;
  }

  function renderShell(contentHtml) {
    main.innerHTML = `
      <div class="browse-container view-enter">
        <div class="section-heading-row">
          <h1 class="section-heading">Category Standings</h1>
          <span class="inline-note">XP &amp; completed duels</span>
        </div>

        ${renderTabs()}
        <section id="rankings-body">${contentHtml}</section>
      </div>
    `;

    for (const tab of main.querySelectorAll("[data-rank-topic]")) {
      tab.addEventListener("click", () => {
        const nextId = tab.getAttribute("data-rank-topic");
        if (nextId === selectedTopicId) return;
        selectedTopicId = nextId;
        window.history.replaceState({}, "", `/rankings/${encodeURIComponent(selectedTopicId)}`);
        loadBoard();
      });
    }
  }

  async function loadBoard() {
    renderShell(`<div class="panel-card">Loading standings...</div>`);
    if (controller) controller.abort();
    controller = new AbortController();

    try {
      const data = await api.getRankings(selectedTopicId, { signal: controller.signal });
      if (destroyed) return;

      if (!data.entries.length) {
        renderShell(`
          <div class="panel-card stack-md" style="text-align:center; padding: 32px 20px;">
            <h2 style="margin:0; font-size:1.15rem; font-weight:800;">No ranked players in ${escapeHtml(data.topic.name)} yet</h2>
            <p class="inline-note">Complete the first duel in ${escapeHtml(data.topic.name)} to appear on this leaderboard.</p>
            <div>
              <button type="button" class="qu-btn qu-btn-coral" id="rank-play-first">Play ${escapeHtml(data.topic.name)}</button>
            </div>
          </div>
        `);
        main.querySelector("#rank-play-first").addEventListener("click", () => {
          navigate(`/topic/${encodeURIComponent(selectedTopicId)}`);
        });
        return;
      }

      const rowsHtml = data.entries
        .map(
          (entry) => `
          <div class="ranking-row ${entry.is_current_player ? "is-me" : ""}">
            <span class="ranking-pos">#${entry.position}</span>
            <div class="ranking-player">
              ${renderAvatarBadge(entry.avatar_id, "sm")}
              <span class="ranking-name">${escapeHtml(entry.nickname)}${entry.is_current_player ? " (You)" : ""}</span>
            </div>
            <span class="ranking-tier">${escapeHtml(entry.tier.name)}</span>
            <span class="ranking-xp">${entry.xp} XP</span>
          </div>`
        )
        .join("");

      renderShell(`<div class="ranking-list">${rowsHtml}</div>`);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      renderShell(`<div class="field-error">${escapeHtml(err.message || "Could not load rankings.")}</div>`);
    }
  }

  loadBoard();

  return {
    destroy() {
      destroyed = true;
      if (controller) controller.abort();
    },
  };
}
