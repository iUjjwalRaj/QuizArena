/** Centralized Web Audio API manager: separate looping music state & one-shot deduplication. */

const STORAGE_KEY = "qa_audio_prefs_v1";
const MANIFEST_URL = "/assets/audio/manifest.json";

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

class AudioManager {
  constructor() {
    this.prefs = loadPrefs();
    this.manifest = null;
    this.cues = new Map();
    this.buffers = new Map();
    this.assetStatus = new Map(); // cueId -> "missing" | "loading" | "loaded" | "failed"

    this.ctx = null;
    this.masterGain = null;
    this.musicGain = null;
    this.sfxGain = null;

    this.unlocked = false;
    this.autoplayRejected = false;
    this.initPromise = null;

    // Looping music state is kept strictly separate from one-shot event deduplication.
    this.desiredLoop = null; // { cueId, contextKey } | null
    this.activeLoop = null; // { cueId, contextKey, source, gainNode } | null
    this.activeOneShotMusic = null; // { cueId, eventKey, source, gainNode } | null
    this.playedOneShotEvents = new Set();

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

  updatePrefs(patch) {
    this.prefs = { ...this.prefs, ...patch };
    savePrefs(this.prefs);
    this._syncGains();
    if (this.prefs.muted || !this.prefs.musicEnabled) {
      this._stopLoopNode(120);
      this._stopOneShotMusic(120);
    } else {
      // Unmuting or re-enabling music resumes desired looping music immediately.
      this._reconcileLoopingMusic();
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
    this.masterGain.gain.setValueAtTime(this.prefs.muted ? 0 : 1, now);
    this.musicGain.gain.setValueAtTime(
      this.prefs.musicEnabled ? this.prefs.musicVolume : 0,
      now
    );
    this.sfxGain.gain.setValueAtTime(
      this.prefs.sfxEnabled ? this.prefs.sfxVolume : 0,
      now
    );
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
          this.assetStatus.set(cue.id, cue.status === "missing" ? "missing" : "loading");
        }
        for (const cue of list) {
          if (cue.status !== "missing") {
            this._preloadCue(cue);
          }
        }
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
      this._reconcileLoopingMusic();
      this._emit();
      return true;
    }
    try {
      await ctx.resume();
      this.unlocked = ctx.state === "running";
      this.autoplayRejected = !this.unlocked;
      if (this.unlocked) {
        for (const cue of this.cues.values()) {
          if (
            cue.status !== "missing" &&
            !this.buffers.has(cue.id) &&
            this.assetStatus.get(cue.id) !== "failed"
          ) {
            this._preloadCue(cue);
          }
        }
        this._reconcileLoopingMusic();
      }
    } catch {
      this.unlocked = false;
      this.autoplayRejected = true;
    }
    this._emit();
    return this.unlocked;
  }

  async _preloadCue(cue) {
    const ctx = this._ensureContext();
    if (!ctx) return;
    try {
      const resp = await fetch(cue.path);
      if (!resp.ok) {
        this.assetStatus.set(cue.id, "failed");
        this._emit();
        return;
      }
      const arrBuf = await resp.arrayBuffer();
      const decoded = await ctx.decodeAudioData(arrBuf);
      this.buffers.set(cue.id, decoded);
      this.assetStatus.set(cue.id, "loaded");
      this._reconcileLoopingMusic();
    } catch {
      this.assetStatus.set(cue.id, "failed");
    }
    this._emit();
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

  _fadeAndStopNode(entry, fadeMs) {
    if (!entry || !entry.source || !entry.gainNode || !this.ctx) return;
    const now = this.ctx.currentTime;
    const fadeSec = Math.max(0.02, fadeMs / 1000);
    try {
      entry.gainNode.gain.cancelScheduledValues(now);
      entry.gainNode.gain.setValueAtTime(entry.gainNode.gain.value, now);
      entry.gainNode.gain.linearRampToValueAtTime(0.0001, now + fadeSec);
      entry.source.stop(now + fadeSec + 0.02);
    } catch {
      // Ignore already-stopped nodes.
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

    const cue = this.cues.get(cueId);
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
    const targetGain = cue.gain ?? 0.45;
    const fadeSec = Math.max(0.02, (cue.fade_in_ms || 180) / 1000);
    gainNode.gain.setValueAtTime(0.0001, now);
    gainNode.gain.linearRampToValueAtTime(targetGain, now + fadeSec);

    src.connect(gainNode);
    gainNode.connect(this.musicGain);
    src.start(0);

    this.activeLoop = { cueId, contextKey, source: src, gainNode };
    this._recordTrigger(cueId, "music_loop", contextKey, true);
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
    const buf = this.buffers.get(cueId);
    if (!cue || !buf || !this.ctx || this.ctx.state !== "running") {
      this._recordTrigger(cueId, "sfx", eventKey, false);
      return false;
    }

    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const gainNode = this.ctx.createGain();
    gainNode.gain.setValueAtTime(cue.gain ?? 0.75, this.ctx.currentTime);
    src.connect(gainNode);
    gainNode.connect(this.sfxGain);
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
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    const cue = this.cues.get(cueId);
    const buf = this.buffers.get(cueId);
    if (!cue || !buf || !this.ctx || this.ctx.state !== "running") {
      this._recordTrigger(cueId, "music_stinger", eventKey, false);
      return false;
    }

    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.loop = false;

    const gainNode = this.ctx.createGain();
    const now = this.ctx.currentTime;
    const targetGain = cue.gain ?? 0.5;
    const fadeSec = Math.max(0.02, (cue.fade_in_ms || 120) / 1000);
    gainNode.gain.setValueAtTime(0.0001, now);
    gainNode.gain.linearRampToValueAtTime(targetGain, now + fadeSec);

    src.connect(gainNode);
    gainNode.connect(this.musicGain);
    src.start(0);

    this.activeOneShotMusic = { cueId, eventKey, source: src, gainNode };
    src.onended = () => {
      if (this.activeOneShotMusic && this.activeOneShotMusic.source === src) {
        this.activeOneShotMusic = null;
        this._emit();
      }
    };

    this._recordTrigger(cueId, "music_stinger", eventKey, true);
    this._emit();
    return true;
  }

  stopMusic(fadeMs = 250) {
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
    const counts = { loaded: 0, missing: 0, failed: 0, loading: 0 };
    for (const st of this.assetStatus.values()) {
      counts[st] = (counts[st] || 0) + 1;
    }
    return {
      unlocked: this.unlocked,
      autoplayRejected: this.autoplayRejected,
      prefs: this.getPrefs(),
      assetCounts: counts,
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
      playedOneShotCount: this.playedOneShotEvents.size,
      triggeredCount: this.triggeredLog.length,
      triggeredLog: [...this.triggeredLog],
    };
  }
}

export const audioManager = new AudioManager();
window.__quizArenaAudio = audioManager;
