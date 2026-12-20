// "Compact rows" for tables on desktop (DESIGN.md: about 40px rows instead of 50px).
//   <button type="button" data-density-toggle aria-pressed="false">Compact rows</button>
// The choice is kept in this browser (localStorage) and applied as <html data-density="compact">.

const KEY = "karobar.density";

function apply(compact) {
  document.documentElement.dataset.density = compact ? "compact" : "comfortable";
  document.querySelectorAll("[data-density-toggle]").forEach((button) => {
    button.setAttribute("aria-pressed", compact ? "true" : "false");
  });
}

export function initDensity(root) {
  let compact = false;
  try {
    compact = localStorage.getItem(KEY) === "compact";
  } catch {
    // Private mode or storage blocked: fall back to comfortable rows.
  }
  apply(compact);
  root.querySelectorAll("[data-density-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      compact = document.documentElement.dataset.density !== "compact";
      apply(compact);
      try {
        localStorage.setItem(KEY, compact ? "compact" : "comfortable");
      } catch {
        // Not saved; it still applies on this page.
      }
    });
  });
}
