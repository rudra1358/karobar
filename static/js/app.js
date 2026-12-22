// App-wide behaviour, as one ES module. Loaded with <script type="module">, which runs
// after the page is parsed. No inline scripts or onclick="" anywhere: the Content Security
// Policy blocks them (D-010). Each feature is wired with data-* attributes instead.

import { initDialogs } from "./dialogs.js";
import { initToasts } from "./toasts.js";
import { initDensity } from "./density.js";
import { initPasswordToggles } from "./password-toggle.js";
import { initCopyButtons } from "./copy.js";
import { initShowIf } from "./show-if.js";
import { initShareFile } from "./share-file.js";
import { initBusyForms } from "./busy.js";
import { initOrderForm } from "./order-form.js";

initDialogs(document);
initToasts(document);
initDensity(document);
initPasswordToggles(document);
initCopyButtons(document);
initShowIf(document);
initShareFile(document);
initBusyForms(document);
initOrderForm(document);

// On a small phone the section's tabs scroll sideways: bring the current one into view.
document.querySelector(".sub-nav [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });

// After htmx swaps new HTML in, wire up anything inside it too.
document.body.addEventListener("htmx:afterSwap", (event) => {
  initDialogs(event.detail.elt);
});
