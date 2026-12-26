// The page when its link to the box fails (2026-12-22): the built page (dist/) in a real Chromium against a mock box
// that falls silent, goes away and comes back. No box, iPhone or car is needed.
//
//   npm run build:offline
//   CHROME=<path to a Chromium> node scripts/check-link.mjs     # needs playwright-core; about 1 minute
//
// What is mocked: the box's HTTP answers and WebSocket, and the decoder (a headless Chromium decodes no H.264).
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const DIST = resolve(fileURLToPath(new URL('.', import.meta.url)), '../dist');
const TOKEN = '0123456789abcdef0123456789abcdef';
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml' };
let chromium;
try { ({ chromium } = await import('playwright-core')); }
catch { ({ chromium } = await import('playwright')); }
const server = createServer(async (req, res) => {
  const path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  const file = join(DIST, path === '/' ? 'index.html' : path);
  try { const body = await readFile(file); res.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream' }); res.end(body); }
  catch { res.writeHead(404); res.end('not found'); }
});
await new Promise(ok => server.listen(0, '127.0.0.1', ok));
const base = `http://127.0.0.1:${server.address().port}/`;
const sleep = ms => new Promise(ok => setTimeout(ok, ms));
/** Waits for `test` to be true and answers how long that took, or null when it did not come in `ms`. */
async function within(ms, test) {
  const start = Date.now();
  for (;;) { if (await test()) return Date.now() - start; if (Date.now() - start > ms) return null; await sleep(50); }
}
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox'] });

function wireConfig(width, height) { const b = Buffer.alloc(11); b[0] = 1; b[1] = 110; b[2] = 1; b.writeUInt32LE(width, 3); b.writeUInt32LE(height, 7); return b; }
function wireFrame(keyframe, sentUs) { const b = Buffer.alloc(75); b[0] = 2; b[1] = 110; b[2] = keyframe ? 1 : 0; b.writeBigUInt64LE(BigInt(sentUs), 3); b.fill(7, 11); return b; }

/** The page and its box. power(false): the box is gone without a word, as when its power is cut: the links it has say
 *  nothing more, new ones do not open, its web server does not answer. power(true): it is back, and knows no old link. */
async function open({ live }) {
  const ctx = await browser.newContext({ viewport: { width: 773, height: 601 }, deviceScaleFactor: 1, locale: 'zh-CN', colorScheme: 'dark' });
  const page = await ctx.newPage(); const errors = []; page.on('pageerror', e => errors.push(e.message));
  let loaded = 0; page.on('load', () => { loaded++; });
  await page.addInitScript(() => {
    class Decoder {
      static isConfigSupported() { return Promise.resolve({ supported: true }); }
      constructor(callbacks) { this.callbacks = callbacks; this.state = 'unconfigured'; this.decodeQueueSize = 0; }
      configure(config) { this.state = 'configured'; this.w = config.codedWidth; this.h = config.codedHeight; }
      decode(chunk) {
        const c = new OffscreenCanvas(this.w, this.h), g = c.getContext('2d', { alpha: false }); g.fillStyle = '#246'; g.fillRect(0, 0, this.w, this.h);
        c.displayWidth = this.w; c.displayHeight = this.h; c.close = () => {}; c.timestamp = chunk.timestamp;
        queueMicrotask(() => { if (this.state === 'configured') this.callbacks.output(c); });
      }
      reset() { this.state = 'unconfigured'; }
      close() { this.state = 'closed'; }
    }
    window.VideoDecoder = Decoder; window.EncodedVideoChunk = class { constructor(init) { Object.assign(this, init); } };
  });
  const box = { gone: false, live, links: new Set(), sentUs: 1_000_000 };
  const display = { width: 774, height: 602, fps: 30, uiScale: 100, hevc: false, areas: [], area: 0 };
  await ctx.route('**/index.html', r => box.gone ? r.abort() : r.fallback());
  // The web server of a box that is gone does not answer; one that has just come back answers 2 s after its first link.
  await ctx.route('**/receiver-access.json', async r => {
    if (box.gone) { while (box.gone) await sleep(50); await sleep(2000); }
    await r.fulfill({ json: { token: TOKEN, settingsPort: 18080 } }).catch(() => {});
  });
  await ctx.route('**/api/display*', r => box.gone ? r.abort() : r.request().method() === 'POST' ? r.fulfill({ json: { ok: true } }) : r.fulfill({ json: display }));
  const stop = ws => { clearInterval(ws.timer); clearInterval(ws.marks); box.links.delete(ws); };
  const stream = ws => {
    ws.send(wireConfig(display.width, display.height)); let first = true;
    ws.timer = setInterval(() => { if (!box.links.has(ws) || !box.live) return; box.sentUs += 33_000; ws.send(wireFrame(first, box.sentUs)); first = false; }, 33);
  };
  await page.routeWebSocket(/\/ws/, ws => {
    box.links.add(ws);
    ws.onMessage(text => { if (!box.links.has(ws)) return; let m; try { m = JSON.parse(text); } catch { return; } if (m.type === 'ping') ws.send('{"type":"pong"}'); });
    ws.onClose(() => stop(ws));
    ws.send(JSON.stringify({ type: 'hello', sessionActive: box.live, deviceName: 'iPhone' }));
    let mark = 0; ws.marks = setInterval(() => { if (box.links.has(ws)) ws.send(`{"type":"mark","mark":${++mark}}`); }, 200);   // as the box does
    if (box.live) stream(ws);
  });
  await page.addInitScript(() => {   // after Playwright's own stand-in for WebSocket, which it wraps
    // A box without power: a new link neither opens nor closes.
    window.boxGone = false; window.linksTried = 0;
    window.WebSocket = new Proxy(window.WebSocket, { construct(target, args) {
      if (/\/ws/.test(args[0])) window.linksTried++;
      if (!window.boxGone) return new target(...args);
      const dead = new EventTarget(); dead.readyState = 0; dead.close = () => { dead.readyState = 3; }; dead.send = () => {}; return dead;
    } });
  });
  box.power = async on => { box.gone = !on; if (!on) for (const ws of [...box.links]) stop(ws); await page.evaluate(gone => { window.boxGone = gone; }, !on); };
  await page.goto(`${base}index.html`);
  const shown = () => page.evaluate(() => { const vis = e => !!e && !e.hidden && getComputedStyle(e).display !== 'none';
    return { state: document.getElementById('app').dataset.state, live: document.getElementById('app').dataset.live, overlay: vis(document.getElementById('overlay')), recovering: vis(document.getElementById('recovering')),
      title: document.getElementById('connection-text').textContent, hint: document.getElementById('connection-hint').textContent, notice: document.getElementById('recovering-text').textContent }; });
  const tried = () => page.evaluate(() => window.linksTried);
  const close = async () => { for (const ws of [...box.links]) stop(ws); await ctx.close(); assert.deepEqual(errors, []); };
  return { page, box, shown, tried, loads: () => loaded, close };
}

const seconds = ms => ms === null ? 'never' : `${(ms / 1000).toFixed(1)} s`;
// 1. Waiting for the iPhone, and the box loses its power for 6 s: the link dies without a word.
{
  const { box, shown, tried, close } = await open({ live: false });
  assert.notEqual(await within(4000, async () => (await shown()).state === 'waiting'), null, 'the page did not get to waiting');
  await sleep(1500);
  const before = await tried(); await box.power(false); const start = Date.now();
  setTimeout(() => { box.live = true; void box.power(true); }, 6000);
  const took = await within(15000, async () => await tried() > before);
  const back = await within(5000, async () => (await shown()).live === 'true') === null ? null : Date.now() - start;
  console.log(`waiting for the iPhone, power cut for 6 s: a new link after ${seconds(took)}, CarPlay after ${seconds(back)}`);
  assert.ok(back !== null && back < 12000, 'a page waiting for the iPhone did not notice that its link had died');
  await close();
}
// 2. Live, and the box goes away: the picture is held for about 8 s, then the screen says what to check. The box comes
//    back, and its web server is slower than the new link: the page is not loaded again under a running CarPlay.
{
  const { box, shown, tried, loads, close } = await open({ live: true });
  assert.notEqual(await within(5000, async () => (await shown()).live === 'true'), null, 'no picture');
  await sleep(1000); await box.power(false);
  const held = await within(14000, async () => (await shown()).recovering);
  const said = await within(20000, async () => { const s = await shown(); return s.overlay && !s.recovering; });
  const { state, hint } = await shown();
  console.log(`live, power cut: noticed after ${seconds(held)}, the screen that says so ${seconds(said)} later`);
  assert.ok(held !== null, 'a page showing CarPlay did not notice that its link had died');
  assert.ok(said !== null && said < 12000, 'the held picture never gave way to the reconnecting screen');
  // What is likely in the first minute; that the box is to be looked at comes after it (2026-12-27, check-car.mjs).
  assert.equal(state, 'reconnecting'); assert.match(hint, /正在启动/);
  await sleep(9000);   // 15 s without a link: the page asks the web server whether it may load itself again
  const failures = await tried(); const start = Date.now(); await box.power(true);
  assert.notEqual(await within(6000, async () => { const s = await shown(); return s.live === 'true' && !s.recovering; }), null, 'no picture after the box came back');
  const back = Date.now() - start; await sleep(4500);
  console.log(`  back: picture after ${seconds(back)} (${failures} tries meanwhile), page loaded ${loads()} time(s)`);
  assert.equal(loads(), 1, 'the page loaded itself again although its link was back');
  assert.equal((await shown()).live, 'true');
  await close();
}
// 3. A session that has ended, the page waiting again, and then the link closes: nothing is held over an empty picture.
{
  const { box, shown, close } = await open({ live: true });
  await within(5000, async () => (await shown()).live === 'true'); await sleep(500);
  box.live = false; for (const ws of box.links) ws.send(JSON.stringify({ type: 'session', sessionActive: false }));
  assert.notEqual(await within(3000, async () => (await shown()).state === 'waiting'), null); await sleep(500);
  const links = [...box.links]; await box.power(false); for (const ws of links) await ws.close({ code: 1001, reason: 'gone' }).catch(() => {});
  await sleep(700); const s = await shown();
  console.log(`session ended, then the link closed: ${s.overlay && !s.recovering ? 'the reconnecting screen' : 'an empty picture held'}`);
  assert.ok(s.overlay && !s.recovering, 'an empty picture was held'); assert.equal(s.state, 'reconnecting');
  await close();
}
await browser.close(); server.close();
console.log('Link checks passed.');
