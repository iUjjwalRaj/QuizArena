/** Brief non-blocking confirmation toast helper. */

export function showToast(message, durationMs = 2400) {
  const root = document.getElementById("toast-root");
  if (!root) return;

  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  root.appendChild(toast);

  window.setTimeout(() => {
    toast.remove();
  }, durationMs);
}
