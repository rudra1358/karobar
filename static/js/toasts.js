// Toasts: short messages after an action ("Item saved"). They appear in #toasts, an
// aria-live region, so screen readers announce them.
//
// Two ways in:
//  1. Server-rendered on page load (Django messages): already in #toasts.
//  2. After an htmx request: the view sends the header
//       HX-Trigger: {"showToast": {"message": "Item saved", "kind": "ok"}}
//     and htmx fires a "showToast" event that we turn into a toast.
//
// Success and info toasts go away after 6 seconds; error toasts stay until closed,
// because people need time to read what went wrong.

const AUTO_HIDE_MS = 6000;

function wire(toast) {
  if (toast.dataset.toastReady) return;
  toast.dataset.toastReady = "1";
  toast.querySelector("[data-toast-close]")?.addEventListener("click", () => toast.remove());
  if (toast.dataset.kind !== "danger") {
    setTimeout(() => toast.remove(), AUTO_HIDE_MS);
  }
}

export function showToast(message, kind = "ok") {
  const region = document.getElementById("toasts");
  const template = document.getElementById("toast-template");
  if (!region || !template) return;
  const toast = template.content.firstElementChild.cloneNode(true);
  toast.dataset.kind = kind;
  toast.classList.add(`toast--${kind}`);
  toast.querySelector("[data-toast-message]").textContent = message;
  region.append(toast);
  wire(toast);
}

export function initToasts(root) {
  root.querySelectorAll(".toast").forEach(wire);
  document.body.addEventListener("showToast", (event) => {
    showToast(event.detail.message, event.detail.kind);
  });
}
