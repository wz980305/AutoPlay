import { startup } from './startup';
import { askAccess, keptAccess } from './access';
startup.mark('bootMs');
// This tab's entry script as index.html names it (a release build: index-<hash>.js), for main.ts to see whether the
// box still serves this page (fresh.ts, 1.6.7).
try { (window as unknown as { playportEntry?: string }).playportEntry = new URL(import.meta.url).pathname.split('/').pop() ?? ''; }
catch { /* unknown: the page then only compares index.html with its first reading */ }
interface BrowserCheck { done: boolean; allowed: boolean; appReady(): void; appFailed(): void }
const check = (window as unknown as { F50BrowserCheck?: BrowserCheck }).F50BrowserCheck;
function start() {
  if (!check) return; // Keep the independent diagnostic visible if its script failed.
  if (!check.done) { setTimeout(start, 50); return; }
  if (check.allowed) void access().then(() => { startup.mark('accessMs'); return import('./main'); }).then(() => check.appReady()).catch(() => check.appFailed());
}
/** The viewer token the box hands to pages on its network, read from the box's own address only: a script any
 *  site could include gave it away (audit 2026-10-13). Without a box (development) the token comes from the URL.
 *  A box that does not answer in time - the page itself may have come out of this browser (public/sw.js) - leaves what
 *  was kept from the last visit. */
async function access() {
  const kept = keptAccess(), answered = await askAccess(kept.token ? 600 : 2000);
  if (!answered) startup.mark('keptAccessMs');
  const { token, port } = answered ?? kept;
  const found = window as unknown as { playportToken?: string; playportBoxSettingsPort?: number };
  if (token) found.playportToken = token;
  if (port) found.playportBoxSettingsPort = port;
}
start();
