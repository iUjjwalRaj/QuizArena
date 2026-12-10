/** Smooth server-anchored countdowns, score count-up, and reduced-motion helpers. */

import { estimatedServerNowMs } from "./store.js";

export function prefersReducedMotion() {
  return Boolean(
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/**
 * Drive a smooth 60fps countdown bar + integer second readout anchored to server deadlines.
 * Never alters authoritative game timing; purely visual interpolation.
 */
export function createCountdownLoop({ getBounds, onTick }) {
  let rafId = 0;
  let running = false;

  function frame() {
    if (!running) return;
    const bounds = getBounds();
    if (bounds && typeof bounds.deadlineMs === "number" && typeof bounds.totalMs === "number") {
      const now = estimatedServerNowMs();
      const remainingMs = Math.max(0, bounds.deadlineMs - now);
      const ratio = bounds.totalMs > 0 ? Math.max(0, Math.min(1, remainingMs / bounds.totalMs)) : 0;
      const secondsLeft = Math.ceil(remainingMs / 1000);
      onTick({ remainingMs, ratio, secondsLeft });
    }
    rafId = window.requestAnimationFrame(frame);
  }

  return {
    start() {
      if (running) return;
      running = true;
      rafId = window.requestAnimationFrame(frame);
    },
    stop() {
      running = false;
      if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    },
  };
}

/** Animate score changes smoothly over ~250 ms (instant when reduced motion is enabled). */
export function animateScoreNumber(el, fromValue, toValue) {
  if (!el) return;
  if (fromValue === toValue || prefersReducedMotion()) {
    el.textContent = String(toValue);
    return;
  }
  const start = performance.now();
  const duration = 250;

  function step(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const current = Math.round(fromValue + (toValue - fromValue) * eased);
    el.textContent = String(current);
    if (t < 1) {
      window.requestAnimationFrame(step);
    }
  }
  window.requestAnimationFrame(step);
}
