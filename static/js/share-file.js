// "Share PDF": hands the PDF file to the phone's own share menu (the Web Share API), so it
// can go straight into a WhatsApp chat. Markup: templates/purchasing/share.html,
//   <div data-share-file="/orders/.../pdf/" data-name="PO.pdf" data-title="..." hidden>
// It stays hidden where the browser can't share files (most computers); the link and the
// Download button do the job there.

function canShareFiles() {
  if (!navigator.canShare || !navigator.share) return false;
  return navigator.canShare({ files: [new File([""], "test.pdf", { type: "application/pdf" })] });
}

async function fetchPdf(url, name) {
  const response = await fetch(url);
  const type = response.headers.get("Content-Type") || "";
  // Signed out meanwhile? Then the answer is the sign-in page, not a PDF.
  if (!response.ok || !type.startsWith("application/pdf")) throw new Error("no PDF");
  return new File([await response.blob()], name, { type: "application/pdf" });
}

export function initShareFile(root) {
  for (const box of root.querySelectorAll("[data-share-file]")) {
    if (box.dataset.ready || !canShareFiles()) continue;
    box.dataset.ready = "1";
    box.hidden = false;
    const button = box.querySelector("button");
    const status = box.querySelector("[role=status]");
    let file = null;
    button.addEventListener("click", async () => {
      button.disabled = true;
      status.textContent = "";
      try {
        file ??= await fetchPdf(box.dataset.shareFile, box.dataset.name);
        await navigator.share({ files: [file], title: box.dataset.title });
      } catch (error) {
        // AbortError: they closed the menu. NotAllowedError: the PDF took so long that the
        // browser no longer counts this as their tap; it's ready now, so the next tap works.
        if (error.name === "NotAllowedError" && file) status.textContent = box.dataset.again;
        else if (error.name !== "AbortError") status.textContent = box.dataset.failed;
      } finally {
        button.disabled = false;
      }
    });
  }
}
