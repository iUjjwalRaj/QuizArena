/** Centralized Web Audio API manager: format fallback, lazy preload, smooth loops, zero leaks. */

const STORAGE_KEY = "qa_audio_prefs_v1";
const MANIFEST_URL = "/assets/audio/manifest.json";
const UNAVAILABLE_STATUSES = new Set(["missing", "unusable_master"]);

const DEFAULT_PREFS = {
  muted: false,
  musicEnabled: true,
  sfxEnabled: true,
  musicVolume: 0.7,
  sfxVolume: 0.85,
};

function loadPrefs() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_PREFS };
    const parsed = JSON.parse(raw);
    return {
      muted: Boolean(parsed.muted),
      musicEnabled: parsed.musicEnabled !== undefined ? Boolean(parsed.musicEnabled) : true,
      sfxEnabled: parsed.sfxEnabled !== undefined ? Boolean(parsed.sfxEnabled) : true,
      musicVolume:
        typeof parsed.musicVolume === "number"
          ? Math.max(0, Math.min(1, parsed.musicVolume))
          : DEFAULT_PREFS.musicVolume,
      sfxVolume:
        typeof parsed.sfxVolume === "number"
          ? Math.max(0, Math.min(1, parsed.sfxVolume))
          : DEFAULT_PREFS.sfxVolume,
    };
  } catch {
    return { ...DEFAULT_PREFS };
  }
}

function savePrefs(prefs) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

function detectOpusSupport() {
  try {
    const probe = document.createElement("audio");
    if (!probe || typeof probe.canPlayType !== "function") return false;
    return probe.canPlayType('audio/ogg; codecs="opus"') !== "";
  } catch {
    return false;
  }
}

class AudioManager {
  constructor() {
    this.prefs = loadPrefs();
    this.manifest = null;
    this.cues = new Map();
    this.buffers = new Map();
    this.assetStatus = new Map(); // cueId -> "missing" | "unusable_master" | "idle" | "loading" | "loaded" | "failed"
    this.loadingPromises = new Map();
    this.supportsOpus = detectOpusSupport();

    this.ctx = null;
    this.masterGain = null;
    this.musicGain = null;
    this.sfxGain = null;

    this.unlocked = false;
    this.autoplayRejected = false;
    this.initPromise = null;

    // Looping music state is strictly separated from one-shot event deduplication.
    this.desiredLoop = null; // { cueId, contextKey } | null
    this.activeLoop = null; // { cueId, contextKey, source, gainNode } | null
    this.activeOneShotMusic = null; // { cueId, eventKey, source, gainNode } | null
    this.pendingOneShotMusic = null; // { cueId, eventKey } | null
    this.activeSfxNodes = new Set();
    this.playedOneShotEvents = new Set();

    this.fetchedUrls = [];
    this.triggeredLog = [];
    this.listeners = new Set();
    this.hooksInstalled = false;
  }

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  _emit() {
    for (const fn of this.listeners) {
      fn(this.getDiagnostics());
    }
  }

  getPrefs() {
    return { ...this.prefs };
  }

  _isCategoryEnabled(cue) {
    if (this.prefs.muted) return false;
    return cue.kind === "music" ? this.prefs.musicEnabled : this.prefs.sfxEnabled;
  }

  updatePrefs(patch) {
    this.prefs = { ...this.prefs, ...patch };
    savePrefs(this.prefs);
    this._syncGains();
    if (this.prefs.muted || !this.prefs.musicEnabled) {
      this._stopLoopNode(120);
      this._stopOneShotMusic(120);
      this.pendingOneShotMusic = null;
    } else {
      this._preloadEligibleCues();
      this._reconcileLoopingMusic();
    }
    if (!this.prefs.muted && this.prefs.sfxEnabled) {
      this._preloadEligibleCues();
    }
    this._emit();
  }

  toggleMute() {
    this.updatePrefs({ muted: !this.prefs.muted });
    return this.prefs.muted;
  }

  _ensureContext() {
    if (this.ctx) return this.ctx;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;

    this.ctx = new AudioCtx();
    this.masterGain = this.ctx.createGain();
    this.musicGain = this.ctx.createGain();
    this.sfxGain = this.ctx.createGain();

    this.musicGain.connect(this.masterGain);
    this.sfxGain.connect(this.masterGain);
    this.masterGain.connect(this.ctx.destination);
    this._syncGains();
    return this.ctx;
  }

  _syncGains() {
    if (!this.ctx || !this.masterGain) return;
    const now = this.ctx.currentTime;
    this.masterGain.gain.setTargetAtTime(this.prefs.muted ? 0 : 1, now, 0.015);
    this.musicGain.gain.setTargetAtTime(
      this.prefs.musicEnabled ? this.prefs.musicVolume : 0,
      now,
      0.02
    );
    this.sfxGain.gain.setTargetAtTime(
      this.prefs.sfxEnabled ? this.prefs.sfxVolume : 0,
      now,
      0.02
    );
  }

  _candidateUrlsForCue(cue) {
    const urls = [];
    if (this.supportsOpus) {
      if (cue.path) urls.push(cue.path);
      if (cue.fallback_path && cue.fallback_path !== cue.path) urls.push(cue.fallback_path);
    } else {
      if (cue.fallback_path) urls.push(cue.fallback_path);
      if (cue.path && cue.path !== cue.fallback_path) urls.push(cue.path);
    }
    return urls;
  }

  _preloadEligibleCues() {
    if (!this.cues.size || this.prefs.muted) return;
    for (const cue of this.cues.values()) {
      if (UNAVAILABLE_STATUSES.has(cue.status)) continue;
      if (!this._isCategoryEnabled(cue)) continue;
      if (this.buffers.has(cue.id)) continue;
      const st = this.assetStatus.get(cue.id);
      if (st === "loading" || st === "failed") continue;
      this._preloadCue(cue);
    }
  }

  async init() {
    if (this.initPromise) return this.initPromise;
    this._installGlobalHooks();

    this.initPromise = (async () => {
      try {
        const resp = await fetch(MANIFEST_URL, { cache: "no-cache" });
        if (!resp.ok) return;
        this.manifest = await resp.json();
        const list = Array.isArray(this.manifest?.cues) ? this.manifest.cues : [];
        for (const cue of list) {
          this.cues.set(cue.id, cue);
          if (UNAVAILABLE_STATUSES.has(cue.status)) {
            this.assetStatus.set(cue.id, cue.status);
          } else {
            this.assetStatus.set(cue.id, "idle");
          }
        }
        // Only download audio assets when audio is unmuted (avoid unnecessary network traffic while muted).
        this._preloadEligibleCues();
      } catch {
        // Manifest failure must never block gameplay.
      } finally {
        this._emit();
      }
    })();

    return this.initPromise;
  }

  _installGlobalHooks() {
    if (this.hooksInstalled) return;
    this.hooksInstalled = true;

    const onGesture = () => {
      this.unlock();
      if (this.unlocked) {
        window.removeEventListener("pointerdown", onGesture);
        window.removeEventListener("keydown", onGesture);
      }
    };
    window.addEventListener("pointerdown", onGesture, { passive: true });
    window.addEventListener("keydown", onGesture, { passive: true });

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") {
        // Pause active looping music while hidden without clearing desiredLoop.
        this._stopLoopNode(120);
        this._stopOneShotMusic(120);
      } else {
        this._reconcileLoopingMusic();
      }
      this._emit();
    });
  }

  async unlock() {
    const ctx = this._ensureContext();
    if (!ctx) return false;
    if (ctx.state === "running") {
      this.unlocked = true;
      this.autoplayRejected = false;
      this._preloadEligibleCues();
      this._reconcileLoopingMusic();
      this._emit();
      return true;
    }
    try {
      await ctx.resume();
      this.unlocked = ctx.state === "running";
      this.autoplayRejected = !this.unlocked;
      if (this.unlocked) {
        this._preloadEligibleCues();
        this._reconcileLoopingMusic();
      }
    } catch {
      this.unlocked = false;
      this.autoplayRejected = true;
    }
    this._emit();
    return this.unlocked;
  }

  _preloadCue(cue) {
    if (this.loadingPromises.has(cue.id)) {
      return this.loadingPromises.get(cue.id);
    }
    if (this.buffers.has(cue.id)) {
      return Promise.resolve(this.buffers.get(cue.id));
    }
    const ctx = this._ensureContext();
    if (!ctx) return Promise.resolve(null);

    this.assetStatus.set(cue.id, "loading");
    this._emit();

    const p = (async () => {
      const candidates = this._candidateUrlsForCue(cue);
      for (const url of candidates) {
        try {
          this.fetchedUrls.push(url);
          const resp = await fetch(url);
          if (!resp.ok) continue;
          const arrBuf = await resp.arrayBuffer();
          const decoded = await ctx.decodeAudioData(arrBuf);
          this.buffers.set(cue.id, decoded);
          this.assetStatus.set(cue.id, "loaded");
          this._reconcileLoopingMusic();
          this._reconcilePendingOneShotMusic();
          this._emit();
          return decoded;
        } catch {
          // Try next candidate URL (e.g. MP3 fallback if Opus decode failed).
        }
      }
      this.assetStatus.set(cue.id, "failed");
      if (this.pendingOneShotMusic && this.pendingOneShotMusic.cueId === cue.id) {
        this.pendingOneShotMusic = null;
      }
      this._emit();
      return null;
    })();

    this.loadingPromises.set(cue.id, p);
    p.finally(() => {
      this.loadingPromises.delete(cue.id);
    });
    return p;
  }

  _recordTrigger(cueId, kind, eventKey, playedAudio) {
    this.triggeredLog.push({
      cueId,
      kind,
      eventKey: eventKey || null,
      assetStatus: this.assetStatus.get(cueId) || "missing",
      playedAudio,
      atMs: Date.now(),
    });
    if (this.triggeredLog.length > 100) {
      this.triggeredLog.shift();
    }
  }

  _disconnectEntry(entry) {
    if (!entry) return;
    try {
      entry.source?.disconnect();
    } catch {}
    try {
      entry.gainNode?.disconnect();
    } catch {}
  }

  _fadeAndStopNode(entry, fadeMs) {
    if (!entry || !entry.source || !entry.gainNode || !this.ctx) return;
    const now = this.ctx.currentTime;
    const fadeSec = Math.max(0.02, fadeMs / 1000);
    try {
      entry.gainNode.gain.cancelScheduledValues(now);
      entry.gainNode.gain.setValueAtTime(Math.max(0.0001, entry.gainNode.gain.value), now);
      entry.gainNode.gain.linearRampToValueAtTime(0.0001, now + fadeSec);
      entry.source.onended = () => this._disconnectEntry(entry);
      entry.source.stop(now + fadeSec + 0.02);
    } catch {
      this._disconnectEntry(entry);
    }
  }

  _stopLoopNode(fadeMs = 200) {
    if (!this.activeLoop) return;
    const prev = this.activeLoop;
    this.activeLoop = null;
    this._fadeAndStopNode(prev, fadeMs);
  }

  _stopOneShotMusic(fadeMs = 200) {
    if (!this.activeOneShotMusic) return;
    const prev = this.activeOneShotMusic;
    this.activeOneShotMusic = null;
    this._fadeAndStopNode(prev, fadeMs);
  }

  _reconcileLoopingMusic() {
    if (!this.desiredLoop) {
      this._stopLoopNode(200);
      return false;
    }

    const { cueId, contextKey } = this.desiredLoop;
    const cue = this.cues.get(cueId);
    if (cue && !UNAVAILABLE_STATUSES.has(cue.status) && !this.buffers.has(cueId)) {
      if (!this.prefs.muted && this.prefs.musicEnabled && this.assetStatus.get(cueId) !== "failed") {
        this._preloadCue(cue);
      }
    }

    const canPlay =
      !this.prefs.muted &&
      this.prefs.musicEnabled &&
      document.visibilityState !== "hidden" &&
      this.ctx &&
      this.ctx.state === "running" &&
      this.buffers.has(cueId);

    if (!canPlay) {
      this._stopLoopNode(150);
      return false;
    }

    if (
      this.activeLoop &&
      this.activeLoop.cueId === cueId &&
      this.activeLoop.contextKey === contextKey
    ) {
      return false;
    }

    this._stopOneShotMusic(150);
    this._stopLoopNode(180);

    const buf = this.buffers.get(cueId);
    if (!cue || !buf) return false;

    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.loop = true;
    if (typeof cue.loop_start_sec === "number") {
      src.loopStart = cue.loop_start_sec;
    }
    if (typeof cue.loop_end_sec === "number") {
      src.loopEnd = cue.loop_end_sec;
    }

    const gainNode = this.ctx.createGain();
    const now = this.ctx.currentTime;
    const targetGain = cue.gain ?? 0.65;
    const fadeSec = Math.max(0.02, (cue.fade_in_ms || 180) / 1000);
    gainNode.gain.setValueAtTime(0.0001, now);
    gainNode.gain.linearRampToValueAtTime(targetGain, now + fadeSec);

    src.connect(gainNode);
    gainNode.connect(this.musicGain);

    const entry = { cueId, contextKey, source: src, gainNode };
    src.onended = () => {
      if (this.activeLoop === entry) {
        this.activeLoop = null;
      }
      this._disconnectEntry(entry);
    };
    src.start(0);

    this.activeLoop = entry;
    this._recordTrigger(cueId, "music_loop", contextKey, true);
    this._emit();
    return true;
  }

  _reconcilePendingOneShotMusic() {
    if (!this.pendingOneShotMusic) return;
    const { cueId, eventKey } = this.pendingOneShotMusic;
    if (
      document.visibilityState === "hidden" ||
      this.prefs.muted ||
      !this.prefs.musicEnabled ||
      !this.ctx ||
      this.ctx.state !== "running"
    ) {
      return;
    }
    if (!this.buffers.has(cueId)) return;
    this.pendingOneShotMusic = null;
    this._startOneShotMusicNode(cueId, eventKey);
  }

  _startOneShotMusicNode(cueId, eventKey) {
    const cue = this.cues.get(cueId);
    const buf = this.buffers.get(cueId);
    if (!cue || !buf || !this.ctx || this.ctx.state !== "running") return false;

    this._stopOneShotMusic(150);

    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.loop = false;

    const gainNode = this.ctx.createGain();
    const now = this.ctx.currentTime;
    const targetGain = cue.gain ?? 0.72;
    const fadeSec = Math.max(0.02, (cue.fade_in_ms || 100) / 1000);
    gainNode.gain.setValueAtTime(0.0001, now);
    gainNode.gain.linearRampToValueAtTime(targetGain, now + fadeSec);

    src.connect(gainNode);
    gainNode.connect(this.musicGain);

    const entry = { cueId, eventKey, source: src, gainNode };
    this.activeOneShotMusic = entry;
    src.onended = () => {
      if (this.activeOneShotMusic === entry) {
        this.activeOneShotMusic = null;
        this._emit();
      }
      this._disconnectEntry(entry);
    };
    src.start(0);

    this._recordTrigger(cueId, "music_stinger", eventKey, true);
    this._emit();
    return true;
  }

  /**
   * Declare the desired looping music for the active view (safe across 750ms polls,
   * reloads, and mute/unmute toggles; never permanently suppressed by one-shot keys).
   */
  setLoopingMusic(cueId, contextKey = "default") {
    const sameDesired =
      this.desiredLoop &&
      this.desiredLoop.cueId === cueId &&
      this.desiredLoop.contextKey === contextKey;

    this.desiredLoop = { cueId, contextKey };
    this.pendingOneShotMusic = null;
    const started = this._reconcileLoopingMusic();
    if (!sameDesired && !started) {
      this._recordTrigger(cueId, "music_loop", contextKey, false);
    }
    return started;
  }

  clearLoopingMusic(fadeMs = 220) {
    this.desiredLoop = null;
    this._stopLoopNode(fadeMs);
    this._emit();
  }

  /**
   * Play a short sound effect once per unique eventKey.
   * Hidden tabs mark the event as seen without playing a backlog on return.
   */
  playSfx(cueId, eventKey = null) {
    if (eventKey) {
      if (this.playedOneShotEvents.has(eventKey)) return false;
      this.playedOneShotEvents.add(eventKey);
    }

    if (document.visibilityState === "hidden") {
      this._recordTrigger(cueId, "sfx", eventKey, false);
      return false;
    }

    if (this.prefs.muted || !this.prefs.sfxEnabled) {
      this._recordTrigger(cueId, "sfx", eventKey, false);
      return false;
    }

    const cue = this.cues.get(cueId);
    if (cue && !UNAVAILABLE_STATUSES.has(cue.status) && !this.buffers.has(cueId)) {
      if (this.assetStatus.get(cueId) !== "failed") {
        this._preloadCue(cue);
      }
    }

    const buf = this.buffers.get(cueId);
    if (!cue || !buf || !this.ctx || this.ctx.state !== "running") {
      this._recordTrigger(cueId, "sfx", eventKey, false);
      return false;
    }

    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const gainNode = this.ctx.createGain();
    gainNode.gain.setValueAtTime(cue.gain ?? 0.85, this.ctx.currentTime);
    src.connect(gainNode);
    gainNode.connect(this.sfxGain);

    const entry = { source: src, gainNode };
    this.activeSfxNodes.add(entry);
    src.onended = () => {
      this.activeSfxNodes.delete(entry);
      this._disconnectEntry(entry);
    };
    src.start(0);
    this._recordTrigger(cueId, "sfx", eventKey, true);
    return true;
  }

  /**
   * Play a non-looping result stinger once per eventKey (stops active loop first).
   */
  playOneShotMusic(cueId, eventKey = null) {
    if (eventKey) {
      if (this.playedOneShotEvents.has(eventKey)) return false;
      this.playedOneShotEvents.add(eventKey);
    }

    this.clearLoopingMusic(180);
    this._stopOneShotMusic(150);

    if (
      document.visibilityState === "hidden" ||
      this.prefs.muted ||
      !this.prefs.musicEnabled
    ) {
      this.pendingOneShotMusic = null;
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    const cue = this.cues.get(cueId);
    if (!cue || UNAVAILABLE_STATUSES.has(cue.status)) {
      this.pendingOneShotMusic = null;
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    if (!this.buffers.has(cueId)) {
      if (this.assetStatus.get(cueId) !== "failed") {
        this.pendingOneShotMusic = { cueId, eventKey };
        this._preloadCue(cue);
      }
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    if (!this.ctx || this.ctx.state !== "running") {
      this.pendingOneShotMusic = null;
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    return this._startOneShotMusicNode(cueId, eventKey);
  }

  stopMusic(fadeMs = 250) {
    this.pendingOneShotMusic = null;
    this.clearLoopingMusic(fadeMs);
    this._stopOneShotMusic(fadeMs);
  }

  getManifestCues() {
    return Array.from(this.cues.values()).map((cue) => ({
      ...cue,
      runtimeStatus: this.assetStatus.get(cue.id) || "missing",
    }));
  }

  getDiagnostics() {
    const counts = {
      loaded: 0,
      missing: 0,
      unusable_master: 0,
      unavailable: 0,
      idle: 0,
      failed: 0,
      loading: 0,
    };
    for (const st of this.assetStatus.values()) {
      counts[st] = (counts[st] || 0) + 1;
    }
    counts.unavailable = counts.missing + counts.unusable_master;

    return {
      unlocked: this.unlocked,
      autoplayRejected: this.autoplayRejected,
      supportsOpus: this.supportsOpus,
      prefs: this.getPrefs(),
      assetCounts: counts,
      fetchedUrls: [...this.fetchedUrls],
      desiredLoop: this.desiredLoop ? { ...this.desiredLoop } : null,
      activeLoop: this.activeLoop
        ? { cueId: this.activeLoop.cueId, contextKey: this.activeLoop.contextKey }
        : null,
      activeOneShotMusic: this.activeOneShotMusic
        ? {
            cueId: this.activeOneShotMusic.cueId,
            eventKey: this.activeOneShotMusic.eventKey,
          }
        : null,
      activeSfxCount: this.activeSfxNodes.size,
      playedOneShotCount: this.playedOneShotEvents.size,
      triggeredCount: this.triggeredLog.length,
      triggeredLog: [...this.triggeredLog],
    };
  }
}

export const audioManager = new AudioManager();
window.__quizArenaAudio = audioManager;
