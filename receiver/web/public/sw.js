// The CarPlay page, kept in the browser (review 2026-12-27, src/keep.ts). It comes from the box whenever the box answers;
// this only steps in when it does not: the box is still starting, or the car is not on its Wi-Fi yet. The page then says
// so and connects by itself, where the browser showed its own error page and stayed there.
//
// Nothing else goes through here: not the picture, not the box's answers, not its access file. A box that goes back to a
// version without this file serves its own page as before, since the box is always asked first.
'use strict';
const KEPT = 'autoplay-page-1';
const PAGE = '/';
// The box answers in a few hundredths of a second when it is there.
const PATIENCE = 2500;
// This page was just taken from here because the box did not answer: its files need not wait for it either.
let alone = 0;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const name of await caches.keys()) if (name !== KEPT) await caches.delete(name);
  await self.clients.claim();
})()));

self.addEventListener('fetch', event => {
  const request = event.request, url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (request.mode === 'navigate') { if (url.pathname === PAGE) event.respondWith(page(request)); }
  else if (url.pathname.startsWith('/assets/') || url.pathname === '/browser-check.js') event.respondWith(file(request, url.pathname));
});

/** From the box, unless it takes longer than PATIENCE: then its answer is not waited for. (Not by aborting: a browser of
 *  some years ago refuses to fetch a page load with anything added to it.) */
function fromBox(request) {
  let timer;
  return Promise.race([fetch(request), new Promise((_, late) => { timer = setTimeout(() => late(new Error('no answer')), PATIENCE); })])
    .finally(() => clearTimeout(timer));
}

async function page(request) {
  const kept = await (await caches.open(KEPT)).match(PAGE);
  if (!kept) return fetch(request);
  try {
    const answer = await fromBox(request);
    if (answer.ok) { alone = 0; return answer; }
  } catch { /* not there */ }
  alone = Date.now();
  return kept;
}

async function file(request, path) {
  const kept = await (await caches.open(KEPT)).match(path);
  if (!kept) return fetch(request);
  // A release's files carry a mark of what is in them in their names: one of that name is that file.
  if (Date.now() - alone < 10_000 || /-[\w-]{8,}\.(?:js|css)$/.test(path)) return kept;
  try {
    const answer = await fromBox(request);
    if (answer.ok) return answer;
  } catch { /* not there */ }
  return kept;
}

self.addEventListener('message', event => {
  const files = event.data?.keep;
  if (Array.isArray(files) && files.length) event.waitUntil(keep(files));
});

/** The page and its files, all or nothing: a page kept without one of its files would open blank. */
async function keep(files) {
  const cache = await caches.open(KEPT), fresh = [];
  const page = await fetch(PAGE, { cache: 'no-store' });
  const text = await page.clone().text();
  // The box was upgraded since that page was loaded: the next one says which files belong together.
  if (!page.ok || !files.some(name => name.endsWith('.js') && name !== '/browser-check.js' && text.includes(name.slice(1)))) return;
  for (const name of files) {
    const marked = /-[\w-]{8,}\.(?:js|css)$/.test(name);
    if (marked && await cache.match(name)) continue;
    const answer = await fetch(name, { cache: 'no-cache' });
    if (!answer.ok) return;
    fresh.push([name, answer]);
  }
  for (const [name, answer] of fresh) await cache.put(name, answer);
  await cache.put(PAGE, page);
  for (const old of await cache.keys()) {
    const path = new URL(old.url).pathname;
    if (path !== PAGE && !files.includes(path)) await cache.delete(old);
  }
}
