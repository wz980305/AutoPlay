/** What the box hands to pages on its network (receiver-access.json): the token of the viewer channel and the port of
 *  its own page. Both are kept in this browser, so that a page opened while the box does not answer - it is still
 *  starting, the car is not on its Wi-Fi yet - connects as soon as it does (review 2026-12-27). Until 1.8.4 such a page
 *  ended at 「无法连接盒子」 with a button to load it again. */
const TOKEN = 'playport-token', PORT = 'f50-box-port';

export interface Access { token: string; port: number }

export function keptAccess(): Access {
  try { return { token: localStorage.getItem(TOKEN) ?? '', port: Number(localStorage.getItem(PORT)) || 0 }; }
  catch { return { token: '', port: 0 }; }
}

/** Asks the box, for ms at the most; null when it did not answer or this page is not its own. */
export async function askAccess(ms: number, fetcher: typeof fetch = (...args) => fetch(...args)): Promise<Access | null> {
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), ms);
  try {
    const response = await fetcher('./receiver-access.json', { cache: 'no-store', credentials: 'same-origin', signal: abort.signal });
    if (!response.ok) return null;
    // Only the token and the settings port are read. The carMusic/tesla fields of older boxes are constants since the
    // Tesla-only build (flags.ts); audioRouteNavigation (1.1.0-1.2.0) is gone with the page's sound (1.3.0).
    const value = await response.json() as { token?: string; settingsPort?: number };
    if (typeof value.token !== 'string' || !/^[0-9a-f]{32}$/.test(value.token)) return null;
    const access = { token: value.token, port: Number.isInteger(value.settingsPort) ? value.settingsPort! : 0 };
    try { localStorage.setItem(TOKEN, access.token); localStorage.setItem(PORT, String(access.port)); } catch { /* for this visit only */ }
    return access;
  } catch { return null; }   // no box behind this page, or not yet
  finally { clearTimeout(timer); }
}
