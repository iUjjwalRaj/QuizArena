/** Centralized API client with same-origin CSRF header and AbortController support. */

export class ApiClientError extends Error {
  constructor(code, message, status = 0, details = {}, isNetwork = false) {
    super(message);
    this.name = "ApiClientError";
    this.code = code;
    this.status = status;
    this.details = details;
    this.isNetwork = isNetwork;
  }
}

async function request(method, path, body = undefined, { signal } = {}) {
  const headers = {
    Accept: "application/json",
  };
  if (method !== "GET" && method !== "HEAD") {
    headers["X-QuizArena-Request"] = "1";
    headers["Content-Type"] = "application/json";
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw err;
    }
    throw new ApiClientError(
      "NETWORK_UNAVAILABLE",
      "Cannot reach the QuizArena server. Check your connection.",
      0,
      {},
      true
    );
  }

  let payload = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const errObj = payload && payload.error ? payload.error : null;
    throw new ApiClientError(
      errObj?.code || `HTTP_${response.status}`,
      errObj?.message || "Something went wrong on the server.",
      response.status,
      errObj?.details || {},
      response.status >= 502
    );
  }

  return payload;
}

export const api = {
  getSession(opts) {
    return request("GET", "/api/session", undefined, opts);
  },
  setupSession(nickname, avatarId, opts) {
    return request("POST", "/api/session/setup", { nickname, avatar_id: avatarId }, opts);
  },
  updateProfile(data, opts) {
    return request("PATCH", "/api/session/profile", data, opts);
  },
  getTopics(opts) {
    return request("GET", "/api/topics", undefined, opts);
  },
  getRankings(topicId, opts) {
    return request("GET", `/api/rankings/${encodeURIComponent(topicId)}`, undefined, opts);
  },
  joinQueue(topicId, opts) {
    return request("POST", "/api/queue/join", { topic_id: topicId }, opts);
  },
  getQueueStatus(opts) {
    return request("GET", "/api/queue/status", undefined, opts);
  },
  cancelQueue(opts) {
    return request("POST", "/api/queue/cancel", {}, opts);
  },
  createRoom(topicId, opts) {
    return request("POST", "/api/rooms", { topic_id: topicId }, opts);
  },
  joinRoom(code, opts) {
    return request("POST", `/api/rooms/${encodeURIComponent(code)}/join`, {}, opts);
  },
  getRoom(code, opts) {
    return request("GET", `/api/rooms/${encodeURIComponent(code)}`, undefined, opts);
  },
  setRoomReady(code, ready, opts) {
    return request("POST", `/api/rooms/${encodeURIComponent(code)}/ready`, { ready }, opts);
  },
  leaveRoom(code, opts) {
    return request("POST", `/api/rooms/${encodeURIComponent(code)}/leave`, {}, opts);
  },
  startPractice(topicId, opts) {
    return request("POST", "/api/practice", { topic_id: topicId }, opts);
  },
  getMatchState(matchId, opts) {
    return request("GET", `/api/matches/${encodeURIComponent(matchId)}`, undefined, opts);
  },
  submitAnswer(matchId, roundNumber, selectedOption, requestId, opts) {
    return request(
      "POST",
      `/api/matches/${encodeURIComponent(matchId)}/answer`,
      {
        round_number: roundNumber,
        selected_option: selectedOption,
        request_id: requestId,
      },
      opts
    );
  },
  leaveMatch(matchId, opts) {
    return request("POST", `/api/matches/${encodeURIComponent(matchId)}/leave`, {}, opts);
  },
  getMatchResults(matchId, opts) {
    return request("GET", `/api/matches/${encodeURIComponent(matchId)}/results`, undefined, opts);
  },
  getRematchState(matchId, opts) {
    return request("GET", `/api/matches/${encodeURIComponent(matchId)}/rematch`, undefined, opts);
  },
  sendRematchAction(matchId, action, opts) {
    return request(
      "POST",
      `/api/matches/${encodeURIComponent(matchId)}/rematch`,
      { action },
      opts
    );
  },
};
