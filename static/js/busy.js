// <form data-busy="Saving…">: after a tap on the main button, it is switched off and says
// it's working. A photo takes a few seconds to go up on a slow network, and people tap
// again. The server saves the form once either way (D-011); this only shows what's going on.

export function initBusyForms(root) {
  for (const form of root.querySelectorAll("form[data-busy]")) {
    if (form.dataset.busyReady) continue;
    form.dataset.busyReady = "1";
    form.addEventListener("submit", (event) => {
      const button = event.submitter;
      if (!button || !button.hasAttribute("data-main")) return;
      // After the browser has read the form: a switched-off button isn't sent with it.
      setTimeout(() => {
        button.disabled = true;
        button.dataset.label = button.innerHTML;
        button.textContent = form.dataset.busy;
      });
    });
    // Back to this page with the Back button: the browser shows it as it was left.
    window.addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      for (const button of form.querySelectorAll("[data-main][data-label]")) {
        button.disabled = false;
        button.innerHTML = button.dataset.label;
      }
    });
  }
}
