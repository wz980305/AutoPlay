/** Leaves this page with the browser (public/sw.js, review 2026-12-27), so that it opens before the box answers: at the
 *  start of a car the owner is often quicker than the box and the car's Wi-Fi, and the bookmark then showed the
 *  browser's own error page, which does not try again and which no record of ours ever saw. The worker is told which
 *  files this page came with, once it has all of them. Nothing happens where the browser has no service workers or
 *  does not trust the box's certificate; the page is then as it was. */
const AFTER_MS = 12_000;   // nothing of this competes with the first picture

export function keepPage(): void {
  if (!isSecureContext || !('serviceWorker' in navigator)) return;
  window.setTimeout(() => {
    navigator.serviceWorker.register('./sw.js')
      .then(() => navigator.serviceWorker.ready)
      .then(registration => registration.active?.postMessage({ keep: pageFiles() }))
      .catch(() => { /* a self-signed certificate, or a browser that keeps nothing */ });
  }, AFTER_MS);
}

/** The files of this page as the browser loaded them: the bundle's, the style sheet, the browser check. */
function pageFiles(): string[] {
  const files = performance.getEntriesByType('resource').map(entry => new URL(entry.name))
    .filter(file => file.origin === location.origin && (file.pathname.startsWith('/assets/') || file.pathname === '/browser-check.js'))
    .map(file => file.pathname);
  return [...new Set(files)];
}
