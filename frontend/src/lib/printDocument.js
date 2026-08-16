/**
 * Trigger window.print with a temporary body class for scoped print CSS.
 * Clean up only after the print dialog/preview closes. A short timeout
 * strips print styles while Chromium preview is still open and blanks the report.
 * @param {string} bodyClass
 */
export function printWithBodyClass(bodyClass) {
  if (!bodyClass || typeof window === "undefined" || typeof window.print !== "function") {
    return;
  }

  const openedDetails = [];
  document.querySelectorAll("details:not([open])").forEach((element) => {
    element.setAttribute("open", "");
    openedDetails.push(element);
  });

  document.body.classList.add(bodyClass);

  let cleaned = false;
  const cleanup = () => {
    if (cleaned) return;
    cleaned = true;
    document.body.classList.remove(bodyClass);
    openedDetails.forEach((element) => element.removeAttribute("open"));
    window.removeEventListener("afterprint", cleanup);
    window.removeEventListener("focus", cleanup);
  };

  window.addEventListener("afterprint", cleanup);
  window.addEventListener("focus", cleanup);

  const runPrint = () => {
    try {
      window.print();
    } catch {
      cleanup();
    }
  };

  window.requestAnimationFrame(() => {
    window.requestAnimationFrame(runPrint);
  });
}
