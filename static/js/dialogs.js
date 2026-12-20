// Native <dialog> confirmations.
//   <button type="button" data-open-dialog="archive-item">Archive item</button>
//   <dialog id="archive-item"> ... <button data-close-dialog>Cancel</button> ... </dialog>
// The browser handles focus trapping, Esc to close and returning focus to the button.

export function initDialogs(root) {
  root.querySelectorAll("[data-open-dialog]").forEach((button) => {
    if (button.dataset.dialogReady) return;
    button.dataset.dialogReady = "1";
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.openDialog);
      if (dialog && typeof dialog.showModal === "function") dialog.showModal();
    });
  });
  root.querySelectorAll("[data-close-dialog]").forEach((button) => {
    if (button.dataset.dialogReady) return;
    button.dataset.dialogReady = "1";
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });
}
