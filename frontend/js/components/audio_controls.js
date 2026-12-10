/** Persistent Audio Settings modal with immediate mute, music/SFX toggles, and honest asset status. */

import { audioManager } from "../audio.js";
import { escapeHtml } from "../store.js";

export function openAudioSettingsModal() {
  const root = document.getElementById("modal-root");
  if (!root) return;

  const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;

  function render() {
    const prefs = audioManager.getPrefs();
    const diag = audioManager.getDiagnostics();
    const cues = audioManager.getManifestCues();
    const missingCount = cues.filter((c) => c.runtimeStatus === "missing").length;
    const loadedCount = cues.filter((c) => c.runtimeStatus === "loaded").length;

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
              <span>Match &amp; result music</span>
              <input type="checkbox" id="audio-music-chk" ${prefs.musicEnabled ? "checked" : ""} style="width:20px; height:20px;" />
            </label>

            <label style="display:flex; align-items:center; justify-content:space-between; min-height:44px; cursor:pointer;">
              <span>Sound effects</span>
              <input type="checkbox" id="audio-sfx-chk" ${prefs.sfxEnabled ? "checked" : ""} style="width:20px; height:20px;" />
            </label>
          </div>

          <div style="padding:12px; border-radius:6px; background:var(--bg-browse-alt); border:1px solid var(--border-light); font-size:0.86rem;">
            <div><strong>Audio Engine:</strong> ${diag.unlocked ? "Unlocked" : "Waiting for user tap"}</div>
            <div style="margin-top:4px;"><strong>QuizUp 2.0 Assets:</strong> ${loadedCount} loaded, ${missingCount} missing</div>
            ${
              missingCount > 0
                ? `<p class="inline-note" style="margin-top:6px; font-size:0.82rem;">Original QuizUp 2.0 audio files are not bundled (${escapeHtml(String(missingCount))} cue files missing in <code>frontend/assets/audio/</code>). Generic beeps are not substituted.</p>`
                : ""
            }
          </div>
        </div>
      </div>
    `;

    const backdrop = root.querySelector(".modal-backdrop");
    const closeBtn = root.querySelector("#audio-close-btn");
    const muteChk = root.querySelector("#audio-mute-chk");
    const musicChk = root.querySelector("#audio-music-chk");
    const sfxChk = root.querySelector("#audio-sfx-chk");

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
    root.innerHTML = "";
    if (previousFocus && typeof previousFocus.focus === "function") {
      previousFocus.focus();
    }
  }

  document.addEventListener("keydown", onKeyDown);
  render();
}
