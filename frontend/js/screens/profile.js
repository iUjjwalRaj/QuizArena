/** Classic QuizUp Profile screen: charcoal hero with white-ringed portrait, real totals, topic tiles, and edit form. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { openAudioSettingsModal } from "../components/audio_controls.js";
import { avatarIcon, renderAvatarBadge, topicIcon, topicTileColor } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { showToast } from "../components/toast.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState, setState } from "../store.js";

export function renderProfileScreen() {
  updateChrome({ mode: "browse", activeNav: "profile", showNav: true, headerTitle: "Profile" });
  audioManager.setLoopingMusic("music_menu", "browse");

  const main = document.getElementById("main-view");
  const state = getState();
  const player = state.player;
  const avatars = state.avatars;
  const controller = new AbortController();

  let selectedAvatar = player?.avatar_id || "compass";
  let saving = false;

  function computeTotals(topics) {
    return {
      matches: topics.reduce((acc, t) => acc + Number(t.completed_matches || 0), 0),
      wins: topics.reduce((acc, t) => acc + Number(t.wins || 0), 0),
      xp: topics.reduce((acc, t) => acc + Number(t.xp || 0), 0),
    };
  }

  function renderHero() {
    const curState = getState();
    const curPlayer = curState.player;
    const totals = computeTotals(curState.topics || []);

    const heroEl = main.querySelector("#profile-hero-wrap");
    if (!heroEl) return;
    heroEl.innerHTML = `
      <div class="charcoal-hero-inner">
        <div style="display:flex; align-items:center; gap:16px; flex-wrap:wrap;">
          ${renderAvatarBadge(curPlayer?.avatar_id, "lg")}
          <div style="min-width:0; flex:1;">
            <h1 style="margin:0 0 4px; font-size:1.55rem; font-weight:800; color:#FFFFFF; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
              ${escapeHtml(curPlayer?.nickname || "Guest")}
            </h1>
            <p style="margin:0; font-size:0.88rem; color:#D2D6DC;">Browser-saved guest profile</p>
          </div>
          <button type="button" class="qu-btn qu-btn-dark-ghost" id="profile-audio-btn">Audio Settings</button>
        </div>

        <div class="profile-stats-row">
          <div>
            <div class="profile-stat-num">${totals.matches}</div>
            <div class="profile-stat-label">Duels</div>
          </div>
          <div>
            <div class="profile-stat-num">${totals.wins}</div>
            <div class="profile-stat-label">Wins</div>
          </div>
          <div>
            <div class="profile-stat-num">${totals.xp}</div>
            <div class="profile-stat-label">Total XP</div>
          </div>
        </div>
      </div>
    `;

    heroEl.querySelector("#profile-audio-btn").addEventListener("click", () => {
      audioManager.unlock();
      openAudioSettingsModal();
    });
  }

  function renderTopics() {
    const grid = main.querySelector("#profile-topics-grid");
    if (!grid) return;
    grid.innerHTML = getState()
      .topics.map((t) => {
        const tileColor = topicTileColor(t.topic_id, t.accent);
        return `
          <button
            type="button"
            class="topic-tile-btn"
            data-open-topic="${escapeHtml(t.topic_id)}"
            style="--topic-accent:${escapeHtml(tileColor)};"
          >
            <span class="topic-tile-square" style="width:76px; height:76px; border-radius:16px;">${topicIcon(t.topic_id)}</span>
            <span class="topic-tile-title">${escapeHtml(t.topic_name)}</span>
            <span class="topic-tile-sub">${escapeHtml(t.tier.name)} · ${t.xp} XP</span>
          </button>
        `;
      })
      .join("");

    for (const btn of grid.querySelectorAll("[data-open-topic]")) {
      btn.addEventListener("click", () => {
        navigate(`/topic/${encodeURIComponent(btn.getAttribute("data-open-topic"))}`);
      });
    }
  }

  main.innerHTML = `
    <div class="view-enter">
      <section id="profile-hero-wrap" class="charcoal-hero"></section>

      <div class="browse-container stack-lg">
        <section aria-labelledby="profile-topics-title">
          <div class="section-heading-row">
            <h2 id="profile-topics-title" class="section-heading">Your Topics</h2>
            <span class="inline-note">Independent XP per category</span>
          </div>
          <div id="profile-topics-grid" class="topic-tiles-grid"></div>
        </section>

        <section class="panel-card stack-md" aria-labelledby="profile-edit-title" style="max-width: 560px;">
          <h2 id="profile-edit-title" style="margin:0; font-size:1.2rem; font-weight:800;">Edit Guest Identity</h2>

          <form id="profile-form" class="stack-md" novalidate>
            <div class="field-group">
              <label for="profile-nickname" class="field-label">Nickname (2–20 characters)</label>
              <input
                id="profile-nickname"
                type="text"
                class="text-input"
                maxlength="20"
                value="${escapeHtml(player?.nickname || "")}"
                required
              />
              <div id="profile-error" class="field-error" role="alert" hidden></div>
            </div>

            <div class="field-group">
              <span class="field-label" id="profile-avatar-label">Avatar</span>
              <div class="avatar-grid" role="group" aria-labelledby="profile-avatar-label">
                ${avatars
                  .map(
                    (av) => `
                    <button
                      type="button"
                      class="avatar-choice"
                      data-profile-avatar="${escapeHtml(av.id)}"
                      aria-pressed="${av.id === selectedAvatar ? "true" : "false"}"
                    >
                      ${avatarIcon(av.id)}
                      <span>${escapeHtml(av.label)}</span>
                    </button>`
                  )
                  .join("")}
              </div>
            </div>

            <button type="submit" class="qu-btn qu-btn-coral" id="profile-save-btn">Save Changes</button>
          </form>
        </section>
      </div>
    </div>
  `;

  renderHero();
  renderTopics();

  const form = main.querySelector("#profile-form");
  const input = main.querySelector("#profile-nickname");
  const errEl = main.querySelector("#profile-error");
  const saveBtn = main.querySelector("#profile-save-btn");
  const avatarBtns = Array.from(main.querySelectorAll("[data-profile-avatar]"));

  for (const btn of avatarBtns) {
    btn.addEventListener("click", () => {
      audioManager.unlock();
      selectedAvatar = btn.getAttribute("data-profile-avatar");
      for (const b of avatarBtns) {
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      }
    });
  }

  input.addEventListener("input", () => {
    errEl.hidden = true;
  });

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    if (saving) return;
    audioManager.unlock();
    errEl.hidden = true;

    const trimmed = input.value.trim().replace(/\s+/g, " ");
    if (trimmed.length < 2 || trimmed.length > 20) {
      errEl.textContent = "Nickname must be 2 to 20 characters.";
      errEl.hidden = false;
      input.focus();
      return;
    }

    saving = true;
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving...";

    try {
      const updated = await api.updateProfile({
        nickname: trimmed,
        avatar_id: selectedAvatar,
      });
      setState({
        player: updated.player,
        topics: updated.topics,
        server_time_ms: updated.server_time_ms,
      });
      updateChrome({ mode: "browse", activeNav: "profile", showNav: true, headerTitle: "Profile" });
      renderHero();
      showToast("Profile updated");
      announceSR("Profile updated");
    } catch (err) {
      errEl.textContent = err.message || "Could not update profile.";
      errEl.hidden = false;
    } finally {
      saving = false;
      saveBtn.disabled = false;
      saveBtn.textContent = "Save Changes";
    }
  });

  api
    .getTopics({ signal: controller.signal })
    .then((data) => {
      if (controller.signal.aborted) return;
      setState({ topics: data.topics, server_time_ms: data.server_time_ms });
      renderHero();
      renderTopics();
    })
    .catch(() => {});

  return {
    destroy() {
      controller.abort();
    },
  };
}
