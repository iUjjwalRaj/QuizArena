/** Accessible modal dialog with focus trapping, Escape handling, and focus restore. */

import { escapeHtml } from "../store.js";

let closeCurrentModal = null;

export function showConfirmDialog({
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  confirmVariant = "qu-btn-coral",
  onConfirm,
}) {
  if (closeCurrentModal) {
    closeCurrentModal();
  }

  const root = document.getElementById("modal-root");
  if (!root) return;

  const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;

  root.innerHTML = `
    <div class="modal-backdrop" role="presentation">
      <div class="modal-dialog" role="dialog" aria-modal="true" aria-labelledby="modal-title" aria-describedby="modal-desc">
        <h2 id="modal-title" class="modal-title">${escapeHtml(title)}</h2>
        <p id="modal-desc" class="inline-note" style="margin-bottom: 20px;">${escapeHtml(message)}</p>
        <div class="row-wrap" style="justify-content: flex-end;">
          <button type="button" class="qu-btn qu-btn-secondary" data-modal-cancel>${escapeHtml(cancelLabel)}</button>
          <button type="button" class="qu-btn ${confirmVariant}" data-modal-confirm>${escapeHtml(confirmLabel)}</button>
        </div>
      </div>
    </div>
  `;

  const backdrop = root.querySelector(".modal-backdrop");
  const dialog = root.querySelector(".modal-dialog");
  const cancelBtn = root.querySelector("[data-modal-cancel]");
  const confirmBtn = root.querySelector("[data-modal-confirm]");

  function cleanup() {
    document.removeEventListener("keydown", onKeyDown);
    root.innerHTML = "";
    closeCurrentModal = null;
    if (previousFocus && typeof previousFocus.focus === "function") {
      previousFocus.focus();
    }
  }

  function onKeyDown(evt) {
    if (evt.key === "Escape") {
      evt.preventDefault();
      cleanup();
      return;
    }
    if (evt.key === "Tab") {
      const focusables = Array.from(
        dialog.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
      ).filter((el) => !el.disabled);
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (evt.shiftKey && document.activeElement === first) {
        evt.preventDefault();
        last.focus();
      } else if (!evt.shiftKey && document.activeElement === last) {
        evt.preventDefault();
        first.focus();
      }
    }
  }

  closeCurrentModal = cleanup;
  document.addEventListener("keydown", onKeyDown);

  backdrop.addEventListener("click", (evt) => {
    if (evt.target === backdrop) cleanup();
  });
  cancelBtn.addEventListener("click", cleanup);
  confirmBtn.addEventListener("click", async () => {
    confirmBtn.disabled = true;
    try {
      await onConfirm();
    } finally {
      cleanup();
    }
  });

  cancelBtn.focus();
}
