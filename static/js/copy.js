// "Copy link" buttons: <button data-copy="input-id" data-copied-label="Copied" hidden>.
// Hidden until this script runs, so people without JavaScript see only the text box,
// which they can still select and copy by hand.

export function initCopyButtons(root) {
  for (const button of root.querySelectorAll("[data-copy]")) {
    const input = document.getElementById(button.dataset.copy);
    if (!input || button.dataset.ready) continue;
    button.dataset.ready = "1";
    button.hidden = false;
    const label = button.textContent;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(input.value);
      } catch {
        input.select();
        document.execCommand("copy");
      }
      button.textContent = button.dataset.copiedLabel;
      setTimeout(() => { button.textContent = label; }, 2500);
    });
  }
}
