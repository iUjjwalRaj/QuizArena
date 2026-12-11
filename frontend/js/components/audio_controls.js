/** Persistent Audio Settings modal with mute, music/SFX toggles, volume sliders, and honest status. */

import { audioManager } from "../audio.js";
import { escapeHtml } from "../store.js";

export function openAudioSettingsModal() {
  const root = document.getElementById("modal-root");
  if (!root) return;

  const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  let unsubscribe = null;

  function renderStatusBox(diag) {
    const cues = audioManager.getManifestCues();
    const unavailable = cues.filter(
      (c) => c.runtimeStatus === "missing" || c.runtimeStatus === "unusable_master"
    );
    const loadedCount = diag.assetCounts.loaded || 0;
    const readyCount = cues.length - unavailable.length;

    const statusEl = root.querySelector("#audio-status-panel");
    if (!statusEl) return;
    statusEl.innerHTML = `
      <div><strong>Audio Engine:</strong> ${diag.unlocked ? "Unlocked" : "Waiting for user tap"} (${diag.supportsOpus ? "Opus OGG" : "MP3 fallback"})</div>
      <div style="margin-top:4px;"><strong>QuizArena Audio Pack:</strong> ${loadedCount}/${readyCount} active cues loaded${unavailable.length ? ` · ${unavailable.length} unavailable` : ""}</div>
      ${
        unavailable.length > 0
          ? `<p class="inline-note" style="margin-top:6px; font-size:0.82rem;">Pending isolated audio for: ${escapeHtml(unavailable.map((c) => (c.id === "sfx_wrong" ? "Incorrect Answer (missing)" : "Time Expired (unusable master)")).join(", "))}.</p>`
          : ""
      }
    `;
  }

  function render() {
    const prefs = audioManager.getPrefs();
    const diag = audioManager.getDiagnostics();
    const musicPct = Math.round((prefs.musicVolume ?? 0.7) * 100);
    const sfxPct = Math.round((prefs.sfxVolume ?? 0.85) * 100);

    root.innerHTML = `
      <div class="modal-backdrop" role="presentation">
        <div class="modal-dialog stack-md" role="dialog" aria-modal="true" aria-labelledby="audio-modal-title">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
            <h2 id="audio-modal-title" class="modal-title" style="margin:0;">Audio Settings</h2>
            <button type="button" class="qu-btn qu-btn-ghost" id="audio-close-btn" style="min-height:40px; padding:6px 12px;">Close</button>
          </div>

          <div class="stack-sm">
            <label style="display:flex; align-items:center; justify-content:space-between; min-height:44px; cursor:pointer;">
              <span><strong>Mute all audio</strong></span>
              <input type="checkbox" id="audio-mute-chk" ${prefs.muted ? "checked" : ""} style="width:20px; height:20px;" />
            </label>

            <label style="display:flex; align-items:center; justify-content:space-between; min-height:44px; cursor:pointer;">
              <span>Menu, battle &amp; result music</span>
              <input type="checkbox" id="audio-music-chk" ${prefs.musicEnabled ? "checked" : ""} style="width:20px; height:20px;" />
            </label>

            <label style="display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:40px;">
              <span style="min-width:110px;">Music volume</span>
              <input type="range" id="audio-music-vol" min="0" max="100" value="${musicPct}" aria-label="Music volume" style="flex:1;" />
              <span id="audio-music-vol-val" style="min-width:38px; text-align:right; font-variant-numeric:tabular-nums;">${musicPct}%</span>
            </label>

            <label style="display:flex; align-items:center; justify-content:space-between; min-height:44px; cursor:pointer;">
              <span>Sound effects</span>
              <input type="checkbox" id="audio-sfx-chk" ${prefs.sfxEnabled ? "checked" : ""} style="width:20px; height:20px;" />
            </label>

            <label style="display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:40px;">
              <span style="min-width:110px;">SFX volume</span>
              <input type="range" id="audio-sfx-vol" min="0" max="100" value="${sfxPct}" aria-label="Sound effects volume" style="flex:1;" />
              <span id="audio-sfx-vol-val" style="min-width:38px; text-align:right; font-variant-numeric:tabular-nums;">${sfxPct}%</span>
            </label>
          </div>

          <div id="audio-status-panel" style="padding:12px; border-radius:6px; background:var(--bg-browse-alt); border:1px solid var(--border-light); font-size:0.86rem;"></div>
        </div>
      </div>
    `;

    renderStatusBox(diag);

    const backdrop = root.querySelector(".modal-backdrop");
    const closeBtn = root.querySelector("#audio-close-btn");
    const muteChk = root.querySelector("#audio-mute-chk");
    const musicChk = root.querySelector("#audio-music-chk");
    const sfxChk = root.querySelector("#audio-sfx-chk");
    const musicVolInput = root.querySelector("#audio-music-vol");
    const sfxVolInput = root.querySelector("#audio-sfx-vol");
    const musicVolLabel = root.querySelector("#audio-music-vol-val");
    const sfxVolLabel = root.querySelector("#audio-sfx-vol-val");

    muteChk.addEventListener("change", () => {
      audioManager.unlock();
      audioManager.updatePrefs({ muted: muteChk.checked });
    });
    musicChk.addEventListener("change", () => {
      audioManager.unlock();
      audioManager.updatePrefs({ musicEnabled: musicChk.checked });
    });
    sfxChk.addEventListener("change", () => {
      audioManager.unlock();
      audioManager.updatePrefs({ sfxEnabled: sfxChk.checked });
    });
    musicVolInput.addEventListener("input", () => {
      audioManager.unlock();
      const val = Number(musicVolInput.value);
      musicVolLabel.textContent = `${val}%`;
      audioManager.updatePrefs({ musicVolume: Math.max(0, Math.min(1, val / 100)) });
    });
    sfxVolInput.addEventListener("input", () => {
      audioManager.unlock();
      const val = Number(sfxVolInput.value);
      sfxVolLabel.textContent = `${val}%`;
      audioManager.updatePrefs({ sfxVolume: Math.max(0, Math.min(1, val / 100)) });
    });

    unsubscribe = audioManager.subscribe((nextDiag) => renderStatusBox(nextDiag));

    closeBtn.addEventListener("click", cleanup);
    backdrop.addEventListener("click", (evt) => {
      if (evt.target === backdrop) cleanup();
    });
    closeBtn.focus();
  }

  function onKeyDown(evt) {
    if (evt.key === "Escape") {
      evt.preventDefault();
      cleanup();
    }
  }

  function cleanup() {
    document.removeEventListener("keydown", onKeyDown);
    if (unsubscribe) {
      unsubscribe();
      unsubscribe = null;
    }
    root.innerHTML = "";
    if (previousFocus && typeof previousFocus.focus === "function") {
      previousFocus.focus();
    }
  }

  document.addEventListener("keydown", onKeyDown);
  render();
}
