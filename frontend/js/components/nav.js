/** Classic QuizUp coral top header, audio toggle, and white phone bottom bar with lightning emblem. */

import { audioManager } from "../audio.js";
import { navigate } from "../router.js";
import { escapeHtml, getState } from "../store.js";
import { openAudioSettingsModal } from "./audio_controls.js";
import { uiIcon } from "./icons.js";

export function updateChrome({
  mode = "browse",
  activeNav = "explore",
  showNav = true,
  headerTitle = "QuizArena",
} = {}) {
  const body = document.body;
  body.classList.toggle("mode-duel", mode === "duel");
  body.classList.toggle("mode-results", mode === "results");
  body.classList.toggle("mode-browse", mode === "browse");
  body.classList.toggle("has-nav", Boolean(showNav));

  const topNav = document.getElementById("top-nav");
  const bottomNav = document.getElementById("bottom-nav");
  if (!topNav || !bottomNav) return;

  if (!showNav || mode === "duel" || mode === "results") {
    topNav.hidden = true;
    topNav.innerHTML = "";
    bottomNav.hidden = true;
    bottomNav.innerHTML = "";
    return;
  }

  const { player } = getState();
  const profileLabel = player ? escapeHtml(player.nickname) : "Profile";
  const muted = audioManager.getPrefs().muted;

  topNav.hidden = false;
  topNav.innerHTML = `
    <div class="top-nav-inner">
      <a href="/" class="brand-link" data-nav-path="/">
        ${uiIcon("brand")}
        <span>${escapeHtml(headerTitle)}</span>
      </a>
      <div class="top-nav-right">
        <nav class="top-nav-links" aria-label="Main navigation">
          <a href="/" class="nav-link" data-nav-path="/" ${activeNav === "explore" ? 'aria-current="page"' : ""}>
            ${uiIcon("explore")}
            <span>Topics</span>
          </a>
          <a href="/rankings" class="nav-link" data-nav-path="/rankings" ${activeNav === "rankings" ? 'aria-current="page"' : ""}>
            ${uiIcon("rankings")}
            <span>Rankings</span>
          </a>
          <a href="/profile" class="nav-link" data-nav-path="/profile" ${activeNav === "profile" ? 'aria-current="page"' : ""}>
            ${uiIcon("profile")}
            <span style="max-width:140px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${profileLabel}</span>
          </a>
        </nav>
        <button
          type="button"
          class="header-icon-btn"
          id="nav-mute-btn"
          aria-label="${muted ? "Unmute audio" : "Mute audio"}"
          title="${muted ? "Audio muted" : "Mute audio"}"
        >
          ${uiIcon(muted ? "soundOff" : "soundOn")}
        </button>
        <button
          type="button"
          class="header-icon-btn"
          id="nav-audio-settings-btn"
          aria-label="Audio settings"
          title="Audio settings"
        >
          <span>Sound</span>
        </button>
      </div>
    </div>
  `;

  bottomNav.hidden = false;
  bottomNav.innerHTML = `
    <div class="bottom-nav-list">
      <div class="bottom-nav-side">
        <a href="/" class="bottom-nav-link" data-nav-path="/" ${activeNav === "explore" ? 'aria-current="page"' : ""}>
          ${uiIcon("explore")}
          <span>Topics</span>
        </a>
        <a href="/rankings" class="bottom-nav-link" data-nav-path="/rankings" ${activeNav === "rankings" ? 'aria-current="page"' : ""}>
          ${uiIcon("rankings")}
          <span>Rankings</span>
        </a>
      </div>

      <button type="button" class="bottom-bolt-btn" id="bottom-play-bolt" aria-label="Quick browse topics">
        ${uiIcon("boltSolid")}
      </button>

      <div class="bottom-nav-side">
        <a href="/profile" class="bottom-nav-link" data-nav-path="/profile" ${activeNav === "profile" ? 'aria-current="page"' : ""}>
          ${uiIcon("profile")}
          <span>Profile</span>
        </a>
        <button type="button" class="bottom-nav-link" id="bottom-audio-btn" style="border:none; background:transparent;">
          ${uiIcon(muted ? "soundOff" : "soundOn")}
          <span>${muted ? "Muted" : "Audio"}</span>
        </button>
      </div>
    </div>
  `;

  for (const el of document.querySelectorAll("[data-nav-path]")) {
    el.addEventListener("click", (evt) => {
      if (evt.metaKey || evt.ctrlKey || evt.shiftKey || evt.altKey) return;
      evt.preventDefault();
      audioManager.unlock();
      navigate(el.getAttribute("data-nav-path"));
    });
  }

  const muteBtn = document.getElementById("nav-mute-btn");
  if (muteBtn) {
    muteBtn.addEventListener("click", () => {
      audioManager.unlock();
      audioManager.toggleMute();
      updateChrome({ mode, activeNav, showNav, headerTitle });
    });
  }

  const audioSettingsBtn = document.getElementById("nav-audio-settings-btn");
  if (audioSettingsBtn) {
    audioSettingsBtn.addEventListener("click", () => {
      audioManager.unlock();
      openAudioSettingsModal();
    });
  }

  const bottomBolt = document.getElementById("bottom-play-bolt");
  if (bottomBolt) {
    bottomBolt.addEventListener("click", () => {
      audioManager.unlock();
      navigate("/");
    });
  }

  const bottomAudio = document.getElementById("bottom-audio-btn");
  if (bottomAudio) {
    bottomAudio.addEventListener("click", () => {
      audioManager.unlock();
      openAudioSettingsModal();
    });
  }
}
