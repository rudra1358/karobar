// "Show" / "Hide" button next to a password box (components/field.html with reveal=True).
// The button is in the HTML but hidden; without JavaScript the box still works, it just
// can't be revealed. Labels come from data-* attributes, so they are translated.

export function initPasswordToggles(root) {
  for (const button of root.querySelectorAll("[data-password-toggle]")) {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input || button.dataset.ready) continue;
    button.dataset.ready = "1";
    button.hidden = false;
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
      button.textContent = show ? button.dataset.hideLabel : button.dataset.showLabel;
      input.focus();
    });
  }
}
