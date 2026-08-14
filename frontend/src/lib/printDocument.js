/**
 * Trigger window.print with a temporary body class for scoped print CSS.
 * @param {string} bodyClass
 */
export function printWithBodyClass(bodyClass) {
  if (!bodyClass || typeof window === "undefined") return;
  document.body.classList.add(bodyClass);
  const cleanup = () => {
    document.body.classList.remove(bodyClass);
    window.removeEventListener("afterprint", cleanup);
  };
  window.addEventListener("afterprint", cleanup);
  window.setTimeout(cleanup, 2000);
  window.print();
}
