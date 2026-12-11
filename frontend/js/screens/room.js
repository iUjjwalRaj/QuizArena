/** Friend waiting room styled in the classic dark QuizUp pre-match family. */

import { api } from "../api.js";
import { audioManager } from "../audio.js";
import { renderAvatarBadge, uiIcon } from "../components/icons.js";
import { updateChrome } from "../components/nav.js";
import { showToast } from "../components/toast.js";
import { navigate } from "../router.js";
import { announceSR, escapeHtml, getState } from "../store.js";

export function renderRoomScreen(code) {
  updateChrome({ mode: "duel", activeNav: "explore", showNav: false });
  audioManager.clearLoopingMusic(220);

  const main = document.getElementById("main-view");
  const normalizedCode = String(code || "").toUpperCase();

  let destroyed = false;
  let pollTimer = 0;
  let activeController = null;
  let currentRoom = null;
  let fatalError = null;
  let togglingReady = false;
  let leaving = false;
  let shellMounted = false;

  async function copyText(text, successLabel) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(successLabel);
    } catch {
      showToast("Copy manually: " + text);
    }
  }

  function renderFatal(title, message) {
    main.innerHTML = `
      <div class="match-wait-stage view-enter">
        <div class="match-wait-inner stack-md" style="padding-top:32px; text-align:center;">
          <h1 style="margin:0; font-size:1.6rem; font-weight:800;">${escapeHtml(title)}</h1>
          <div class="duel-banner" style="border-color:var(--duel-red);" role="alert">${escapeHtml(message)}</div>
          <div>
            <button type="button" class="qu-btn qu-btn-coral" id="room-error-back">Back to Topics</button>
          </div>
        </div>
      </div>
    `;
    main.querySelector("#room-error-back").addEventListener("click", () => {
      navigate("/", { replace: true });
    });
  }

  function mountShell(room) {
    shellMounted = true;
    const inviteUrl = `${window.location.origin}${room.invite_path}`;

    main.innerHTML = `
      <div class="match-wait-stage view-enter">
        <div class="match-wait-inner stack-lg" style="padding-top:16px;">
          <div>
            <p style="margin:0 0 4px; color:var(--duel-cyan); font-weight:700; font-size:0.9rem;">
              Friend Challenge · ${escapeHtml(room.topic.name)}
            </p>
            <h1 style="margin:0; font-size:1.75rem; font-weight:800;">Waiting Room</h1>
          </div>

          <div class="room-code-box">
            <div>
              <div style="font-size:0.8rem; color:#9FA5B0; text-transform:uppercase; font-weight:700;">Room Code</div>
              <div class="room-code-value" id="room-code-text">${escapeHtml(room.code)}</div>
            </div>
            <div class="row-wrap">
              <button type="button" class="qu-btn qu-btn-dark-ghost" id="copy-code-btn">${uiIcon("copy")}<span>Copy code</span></button>
              <button type="button" class="qu-btn qu-btn-dark-ghost" id="copy-link-btn">${uiIcon("copy")}<span>Copy invite link</span></button>
            </div>
          </div>

          <div id="room-slots" class="slots-grid"></div>

          <div id="room-status-note" style="color:#9FA5B0; font-size:0.92rem;" aria-live="polite"></div>
          <div id="room-inline-error" class="duel-banner" role="alert" hidden></div>

          <div class="row-wrap" style="justify-content:space-between;">
            <button type="button" class="qu-btn qu-btn-dark-ghost" id="room-leave-btn">Leave Room</button>
            <button type="button" class="qu-btn qu-btn-coral" id="room-ready-btn">I'm Ready</button>
          </div>
        </div>
      </div>
    `;

    main.querySelector("#copy-code-btn").addEventListener("click", () => {
      copyText(room.code, `Room code ${room.code} copied`);
    });
    main.querySelector("#copy-link-btn").addEventListener("click", () => {
      copyText(inviteUrl, "Invite link copied");
    });

    main.querySelector("#room-ready-btn").addEventListener("click", async () => {
      if (togglingReady || !currentRoom) return;
      audioManager.unlock();
      const myReady = currentRoom.is_host ? currentRoom.host.ready : Boolean(currentRoom.guest?.ready);
      togglingReady = true;
      const readyBtn = main.querySelector("#room-ready-btn");
      readyBtn.disabled = true;
      try {
        const updated = await api.setRoomReady(normalizedCode, !myReady);
        if (destroyed) return;
        currentRoom = updated;
        patchRoom(updated);
      } catch (err) {
        const errEl = main.querySelector("#room-inline-error");
        errEl.textContent = err.message || "Could not update ready state.";
        errEl.hidden = false;
      } finally {
        togglingReady = false;
        if (!destroyed && main.querySelector("#room-ready-btn")) {
          main.querySelector("#room-ready-btn").disabled = false;
        }
      }
    });

    main.querySelector("#room-leave-btn").addEventListener("click", async () => {
      if (leaving) return;
      leaving = true;
      window.clearTimeout(pollTimer);
      if (activeController) activeController.abort();
      try {
        await api.leaveRoom(normalizedCode);
      } catch {
        // Navigate away cleanly.
      }
      if (!destroyed) {
        navigate(`/topic/${encodeURIComponent(room.topic.id)}`, { replace: true });
      }
    });
  }

  function renderSlot(slotPlayer, roleLabel) {
    if (!slotPlayer) {
      return `
        <div class="player-slot player-slot--empty">
          <span>Waiting for friend to join...</span>
        </div>
      `;
    }
    return `
      <div class="player-slot">
        <div class="player-slot-id">
          ${renderAvatarBadge(slotPlayer.avatar_id, "md")}
          <div style="min-width:0;">
            <div class="player-slot-name">${escapeHtml(slotPlayer.nickname)}${slotPlayer.is_me ? " (You)" : ""}</div>
            <div style="font-size:0.78rem; color:#9FA5B0;">${escapeHtml(roleLabel)}</div>
          </div>
        </div>
        <span class="ready-pill ${slotPlayer.ready ? "ready-pill--ready" : ""}">
          ${slotPlayer.ready ? "Ready" : "Not ready"}
        </span>
      </div>
    `;
  }

  function patchRoom(room) {
    if (room.status === "started" && room.match_id) {
      window.clearTimeout(pollTimer);
      audioManager.playSfx("sfx_match_found", `${room.match_id}:found`);
      navigate(`/match/${encodeURIComponent(room.match_id)}`, { replace: true });
      return;
    }
    if (room.status === "expired") {
      renderFatal("Room expired", "This friend room code has expired.");
      return;
    }
    if (room.status === "canceled") {
      renderFatal("Room closed", "The host closed this friend room.");
      return;
    }

    if (!shellMounted) {
      mountShell(room);
    }

    const slotsEl = main.querySelector("#room-slots");
    const statusEl = main.querySelector("#room-status-note");
    const readyBtn = main.querySelector("#room-ready-btn");

    const nextSlotsHtml = renderSlot(room.host, "Host") + renderSlot(room.guest, "Guest");
    if (slotsEl.innerHTML !== nextSlotsHtml) {
      slotsEl.innerHTML = nextSlotsHtml;
    }

    const myReady = room.is_host ? room.host.ready : Boolean(room.guest?.ready);
    readyBtn.textContent = myReady ? "Cancel Ready" : "I'm Ready";
    readyBtn.className = myReady ? "qu-btn qu-btn-dark-ghost" : "qu-btn qu-btn-coral";

    if (!room.guest) {
      statusEl.textContent = "Share the room code or invite link. Both players must mark ready to begin.";
    } else if (room.host.ready && room.guest.ready) {
      statusEl.textContent = "Both players ready! Starting match...";
    } else {
      statusEl.textContent = "Waiting for both players to mark ready.";
    }
  }

  async function pollOnce() {
    if (destroyed || fatalError) return;
    if (activeController) activeController.abort();
    activeController = new AbortController();

    try {
      let room;
      if (!currentRoom) {
        try {
          room = await api.getRoom(normalizedCode, { signal: activeController.signal });
        } catch (getErr) {
          if (getErr.code === "FORBIDDEN") {
            room = await api.joinRoom(normalizedCode, { signal: activeController.signal });
          } else {
            throw getErr;
          }
        }
      } else {
        room = await api.getRoom(normalizedCode, { signal: activeController.signal });
      }

      if (destroyed) return;
      currentRoom = room;
      patchRoom(room);
      const errEl = main.querySelector("#room-inline-error");
      if (errEl) errEl.hidden = true;
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!currentRoom) {
        fatalError = err.message || "Could not open room.";
        announceSR(fatalError);
        const titleMap = {
          ROOM_NOT_FOUND: "Room not found",
          ROOM_EXPIRED: "Room expired",
          ROOM_FULL: "Room is full",
          ROOM_CANCELED: "Room closed",
          ROOM_ALREADY_STARTED: "Match already started",
          ROOM_SELF_JOIN: "Cannot join own room",
        };
        renderFatal(titleMap[err.code] || "Room unavailable", fatalError);
        return;
      }
      const errEl = main.querySelector("#room-inline-error");
      if (errEl) {
        errEl.textContent = err.message || "Reconnecting to room...";
        errEl.hidden = false;
      }
    }

    if (!destroyed && !fatalError && currentRoom?.status === "waiting") {
      pollTimer = window.setTimeout(pollOnce, getState().pollIntervalMs || 750);
    }
  }

  pollOnce();

  return {
    destroy() {
      destroyed = true;
      window.clearTimeout(pollTimer);
      if (activeController) activeController.abort();
    },
  };
}
