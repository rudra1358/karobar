// App-wide behaviour, as one ES module. Loaded with <script type="module">, which runs
// after the page is parsed. No inline scripts or onclick="" anywhere: the Content Security
// Policy blocks them (D-010). Each feature is wired with data-* attributes instead.

import { initDialogs } from "./dialogs.js";
import { initToasts } from "./toasts.js";
import { initDensity } from "./density.js";

initDialogs(document);
initToasts(document);
initDensity(document);

// After htmx swaps new HTML in, wire up anything inside it too.
document.body.addEventListener("htmx:afterSwap", (event) => {
  initDialogs(event.detail.elt);
});
