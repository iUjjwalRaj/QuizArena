/** Lightweight application state store and server-clock offset tracking. */

const state = {
  authenticated: false,
  player: null,
  avatars: [],
  topics: [],
  active: {
    active_match_id: null,
    active_match_mode: null,
    active_room_code: null,
    active_queue_topic: null,
  },
  pendingInviteCode: null,
  pollIntervalMs: 750,
  serverClockOffsetMs: 0,
  lastTopicMode: {},
};

const listeners = new Set();

export function getState() {
  return state;
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setState(patch) {
  Object.assign(state, patch);
  if (typeof patch.server_time_ms === "number") {
    state.serverClockOffsetMs = patch.server_time_ms - Date.now();
  }
  for (const fn of listeners) {
    fn(state);
  }
}

export function syncServerClock(serverTimeMs) {
  if (typeof serverTimeMs === "number") {
    state.serverClockOffsetMs = serverTimeMs - Date.now();
  }
}

export function estimatedServerNowMs() {
  return Date.now() + state.serverClockOffsetMs;
}

export function setTopicPreferredMode(topicId, mode) {
  state.lastTopicMode[topicId] = mode;
}

export function getTopicPreferredMode(topicId) {
  return state.lastTopicMode[topicId] || "random";
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function announceSR(message) {
  const el = document.getElementById("sr-announcer");
  if (!el) return;
  el.textContent = "";
  window.requestAnimationFrame(() => {
    el.textContent = message;
  });
}
