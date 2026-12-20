// Show a part of a form only when a radio button has a value:
// <div data-show-if="gst_registered=True"> ... </div>
// Without JavaScript everything stays visible, and the server checks the answers anyway.

export function initShowIf(root) {
  for (const block of root.querySelectorAll("[data-show-if]")) {
    const [name, value] = block.dataset.showIf.split("=");
    const form = block.closest("form");
    if (!form) continue;
    const update = () => {
      const checked = form.querySelector(`input[name="${name}"]:checked`);
      block.hidden = !checked || checked.value !== value;
    };
    form.addEventListener("change", (event) => {
      if (event.target.name === name) update();
    });
    update();
  }
}
