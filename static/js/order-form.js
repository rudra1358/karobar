// The purchase order form (templates/purchasing/order_form.html).
//
// Without this file the form still works: Remove, Find and the item buttons submit the
// form and the server sends the page back. With it:
// - Remove takes the line away in place.
// - After htmx adds a line, its quantity box gets the focus and the search is cleared.
// - Enter in a line's box jumps to "Add another item" (the next line), instead of
//   submitting the form. Enter in the search box adds the first item found (if the
//   results haven't come yet, it searches now and adds the first one when they do).
// Each change sends "lines-changed" to the form, and htmx then asks for new totals.

function changed(form) {
  form.dispatchEvent(new CustomEvent("lines-changed"));
}

export function initOrderForm(root) {
  const form = root.querySelector("#order-form");
  if (!form || form.dataset.orderReady) return;
  form.dataset.orderReady = "1";
  const search = form.querySelector("[data-item-search]");
  const lines = form.querySelector("#order-lines");
  let addWhenFound = false;

  form.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-remove-line]");
    if (!remove) return;
    event.preventDefault();
    // Hidden and switched off rather than deleted: disabled boxes aren't sent, and a
    // totals reply already on its way can still find the line's result to update.
    const block = remove.closest("[data-order-line]");
    if (block) {
      block.hidden = true;
      block.querySelectorAll("input, select, textarea, button").forEach((box) => {
        box.disabled = true;
      });
    }
    changed(form);
    search?.focus();
  });

  form.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    const target = event.target;
    if (target === search) {
      event.preventDefault();
      const first = form.querySelector("[data-add-item]");
      if (first && !search.dataset.typedSince) {
        first.click();
      } else if (search.value.trim().length >= 2) {
        addWhenFound = true;
        search.dispatchEvent(new Event("search"));
      }
      return;
    }
    if (target.matches("input") && target.closest("[data-order-line]")) {
      event.preventDefault();
      search?.focus();
    }
  });

  // Results on screen belong to what was typed before? Then Enter must wait for new ones.
  search?.addEventListener("input", () => {
    search.dataset.typedSince = "1";
  });

  document.body.addEventListener("htmx:afterSettle", (event) => {
    if (event.detail.requestConfig?.elt === search) {
      delete search.dataset.typedSince;
      if (addWhenFound) {
        addWhenFound = false;
        form.querySelector("[data-add-item]")?.click();
      }
      return;
    }
    if (event.detail.target !== lines) return;
    const added = lines.querySelector("[data-order-line]:last-of-type");
    if (search) search.value = "";
    const results = form.querySelector("#item-results");
    if (results) results.replaceChildren();
    changed(form);
    // Someone quick may already be typing in the new line: leave the cursor where it is.
    if (!added?.contains(document.activeElement)) {
      added?.querySelector("input[inputmode]")?.focus();
    }
  });
}
