/** First-visit guest setup screen styled in the classic QuizUp coral/white family. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { avatarIcon, uiIcon } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState, setState } from "../store.js";

export function renderSetupScreen() {
  updateChrome({ mode: "browse", activeNav: "explore", showNav: false });

  const main = document.getElementById("main-view");
  const state = getState();
  const avatars = state.avatars.length
    ? state.avatars
    : [
        { id: "compass", label: "Compass" },
        { id: "owl", label: "Owl" },
        { id: "fox", label: "Fox" },
        { id: "bolt", label: "Spark" },
        { id: "crest", label: "Crest" },
        { id: "lotus", label: "Lotus" },
        { id: "prism", label: "Prism" },
        { id: "wave", label: "Wave" },
      ];

  let selectedAvatar = avatars[0].id;
  let submitting = false;

  const inviteNote = state.pendingInviteCode
    ? `<div style="padding:10px 14px; border-radius:6px; background:#FFF1F1; border:1px solid #F05557; color:#22252A; font-size:0.92rem;">
         You were invited to room <strong>${escapeHtml(state.pendingInviteCode)}</strong>. Pick a nickname to join.
       </div>`
    : "";

  main.innerHTML = `
    <div style="background: var(--header-coral); color:#FFFFFF; padding: 16px;">
      <div class="narrow-container" style="padding:0; display:flex; align-items:center; gap:10px;">
        ${uiIcon("brand")}
        <span style="font-size:1.3rem; font-weight:800; letter-spacing:-0.02em;">QuizArena</span>
      </div>
    </div>

    <div class="narrow-container view-enter">
      <section class="panel-card stack-lg" aria-labelledby="setup-heading">
        <div>
          <h1 id="setup-heading" style="margin:0 0 6px; font-size:1.6rem; font-weight:800;">Pick a nickname to play</h1>
          <p class="inline-note">No password needed. Guest progress is stored in this browser.</p>
        </div>

        ${inviteNote}

        <form id="setup-form" class="stack-md" novalidate>
          <div class="field-group">
            <label for="setup-nickname" class="field-label">Nickname (2–20 characters)</label>
            <input
              id="setup-nickname"
              name="nickname"
              type="text"
              class="text-input"
              maxlength="20"
              autocomplete="nickname"
              placeholder="e.g. Aarav"
              required
            />
            <div id="setup-error" class="field-error" role="alert" hidden></div>
          </div>

          <div class="field-group">
            <span class="field-label" id="avatar-label">Choose an avatar</span>
            <div class="avatar-grid" role="group" aria-labelledby="avatar-label">
              ${avatars
                .map(
                  (av) => `
                  <button
                    type="button"
                    class="avatar-choice"
                    data-avatar-id="${escapeHtml(av.id)}"
                    aria-pressed="${av.id === selectedAvatar ? "true" : "false"}"
                  >
                    ${avatarIcon(av.id)}
                    <span>${escapeHtml(av.label)}</span>
                  </button>`
                )
                .join("")}
            </div>
          </div>

          <button id="setup-submit" type="submit" class="qu-btn qu-btn-coral qu-btn-full">Continue</button>
        </form>
      </section>
    </div>
  `;

  const form = main.querySelector("#setup-form");
  const input = main.querySelector("#setup-nickname");
  const errEl = main.querySelector("#setup-error");
  const submitBtn = main.querySelector("#setup-submit");
  const avatarBtns = Array.from(main.querySelectorAll("[data-avatar-id]"));

  function showError(msg) {
    errEl.textContent = msg;
    errEl.hidden = false;
    announceSR(msg);
  }

  function clearError() {
    errEl.textContent = "";
    errEl.hidden = true;
  }

  for (const btn of avatarBtns) {
    btn.addEventListener("click", () => {
      audioManager.unlock();
      selectedAvatar = btn.getAttribute("data-avatar-id");
      for (const b of avatarBtns) {
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      }
    });
  }

  input.addEventListener("input", clearError);

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    if (submitting) return;
    audioManager.unlock();
    clearError();

    const trimmed = input.value.trim().replace(/\s+/g, " ");
    if (trimmed.length < 2 || trimmed.length > 20) {
      showError("Nickname must be 2 to 20 characters.");
      input.focus();
      return;
    }

    submitting = true;
    submitBtn.disabled = true;
    submitBtn.textContent = "Setting up...";

    try {
      const data = await api.setupSession(trimmed, selectedAvatar);
      audioManager.playSfx("sfx_ui_tap");
      setState({
        authenticated: true,
        player: data.player,
        topics: data.topics,
        server_time_ms: data.server_time_ms,
      });

      const pendingCode = getState().pendingInviteCode;
      if (pendingCode) {
        setState({ pendingInviteCode: null });
        try {
          await api.joinRoom(pendingCode);
        } catch {
          // Room screen shows exact expired/full/invalid state.
        }
        navigate(`/room/${encodeURIComponent(pendingCode)}`, { replace: true });
        return;
      }

      navigate("/", { replace: true });
    } catch (err) {
      showError(err.message || "Could not create guest profile.");
    } finally {
      submitting = false;
      submitBtn.disabled = false;
      submitBtn.textContent = "Continue";
    }
  });

  input.focus();

  return { destroy() {} };
}
