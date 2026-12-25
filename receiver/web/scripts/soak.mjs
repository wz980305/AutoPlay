// The page over a long drive, in a few minutes (review 2026-12-25): the built page (dist/) in a Chromium whose window
// is the Tesla's, against a mock box that streams 60 frames a second over a real WebSocket. What the page's own work
// on a frame costs the main thread, and what it holds after the link was cut, the session ended and the settings
// panel was visited many times over. Not part of the build's checks (it takes about four minutes): run it when the
// frame path, the reconnection or the panel changed. check-pixels.mjs keeps the one figure that regressed before
// (style work for every frame) under every build.
//
//   npm run build:offline
//   CHROME=<path to a Chromium> node scripts/soak.mjs        # needs playwright-core
//   STEADY_S=60 CYCLES=40 FRAME_MS=16.7 are the defaults
//
// What is real: the page as built, its WebSocket client, its parsing, its canvas, its timers, the browser's own
// counts of script time, style recalculations, layouts, heap, nodes and listeners. What is mocked: the box, and the
// decoder, which hands back one prepared picture for every frame (a headless Chromium decodes no H.264), so decoding
// itself costs nothing here and the figures are the page's share alone.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createHash, randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = fileURLToPath(new URL('.', import.meta.url));
const DIST = resolve(here, '../dist');
const TOKEN = '0123456789abcdef0123456789abcdef';
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml' };
const FRAME_MS = Number(process.env.FRAME_MS ?? 16.7), STEADY_S = Number(process.env.STEADY_S ?? 60), CYCLES = Number(process.env.CYCLES ?? 40);
const { chromium } = await import('playwright-core');
const sleep = ms => new Promise(ok => setTimeout(ok, ms));
const display = { width: 1184, height: 920, fps: 60, uiScale: 100, areas: [], area: 0 };
const asked = new Map();
const sockets = new Set();
const box = { timer: null, sentUs: 5_000_000, needKey: true, mark: 0, markTimer: null, acks: 0, texts: 0, frames: 0, keyReqs: 0 };

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x'); const path = decodeURIComponent(url.pathname);
  asked.set(`${req.method} ${path}`, (asked.get(`${req.method} ${path}`) ?? 0) + 1);
  if (path === '/receiver-access.json') { res.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }); res.end(JSON.stringify({ token: TOKEN, settingsPort: 18080 })); return; }
  if (path.startsWith('/api/display')) { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(req.method === 'POST' ? { ok: true } : display)); return; }
  if (path.startsWith('/api/')) { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end('{}'); return; }
  if (path === '/favicon.ico') { res.writeHead(204); res.end(); return; }
  const file = join(DIST, path === '/' ? 'index.html' : path);
  try { const body = await readFile(file); res.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream', 'Cache-Control': 'no-cache' }); res.end(body); }
  catch { res.writeHead(404); res.end('not found'); }
});
function frameOut(opcode, payload) {
  const n = payload.length; let head;
  if (n < 126) head = Buffer.from([0x80 | opcode, n]);
  else if (n < 65536) { head = Buffer.alloc(4); head[0] = 0x80 | opcode; head[1] = 126; head.writeUInt16BE(n, 2); }
  else { head = Buffer.alloc(10); head[0] = 0x80 | opcode; head[1] = 127; head.writeBigUInt64BE(BigInt(n), 2); }
  return Buffer.concat([head, payload]);
}
server.on('upgrade', (req, socket) => {
  const accept = createHash('sha1').update(req.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
  socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
  socket.setNoDelay(true);
  const ws = { socket, text: s => socket.write(frameOut(1, Buffer.from(s))), binary: b => socket.write(frameOut(2, b)) };
  sockets.add(ws);
  let pending = Buffer.alloc(0);
  socket.on('data', chunk => {
    pending = Buffer.concat([pending, chunk]);
    for (;;) {
      if (pending.length < 2) return;
      const opcode = pending[0] & 15; let n = pending[1] & 127, at = 2;
      if (n === 126) { if (pending.length < 4) return; n = pending.readUInt16BE(2); at = 4; }
      else if (n === 127) { if (pending.length < 10) return; n = Number(pending.readBigUInt64BE(2)); at = 10; }
      if (pending.length < at + 4 + n) return;
      const mask = pending.subarray(at, at + 4), body = Buffer.from(pending.subarray(at + 4, at + 4 + n));
      for (let i = 0; i < n; i++) body[i] ^= mask[i & 3];
      pending = pending.subarray(at + 4 + n);
      if (opcode === 8) { socket.end(); return; }
      if (opcode !== 1) continue;
      box.texts++;
      let m; try { m = JSON.parse(body.toString()); } catch { continue; }
      if (m.type === 'ping') ws.text(JSON.stringify({ type: 'pong' }));
      else if (m.type === 'keyframe') { box.needKey = true; box.keyReqs++; }
      else if (m.type === 'ack') box.acks++;
    }
  });
  const gone = () => sockets.delete(ws);
  socket.on('close', gone); socket.on('error', gone);
  ws.text(JSON.stringify({ type: 'hello', sessionActive: true, deviceName: 'iPhone' }));
  startStream();
});
function wireConfig(width, height) { const b = Buffer.alloc(11); b[0] = 1; b[1] = 110; b[2] = 1; b.writeUInt32LE(width, 3); b.writeUInt32LE(height, 7); return b; }
const bodies = { key: randomBytes(60_000), small: randomBytes(7_000) };
function wireFrame(keyframe, sentUs) {
  const body = keyframe ? bodies.key : bodies.small;
  const b = Buffer.alloc(11 + body.length); b[0] = 2; b[1] = 110; b[2] = keyframe ? 1 : 0; b.writeBigUInt64LE(BigInt(Math.round(sentUs)), 3); body.copy(b, 11); return b;
}
const say = message => { for (const ws of sockets) ws.text(JSON.stringify(message)); };
const binary = bytes => { for (const ws of sockets) ws.binary(bytes); };
function stopStream() { clearInterval(box.timer); box.timer = null; clearInterval(box.markTimer); box.markTimer = null; }
function startStream() {
  stopStream(); box.needKey = true; binary(wireConfig(display.width, display.height));
  let next = performance.now();
  box.timer = setInterval(() => {            // a fixed pace whatever the timer's own jitter
    const now = performance.now();
    while (next <= now) { next += FRAME_MS; box.sentUs += FRAME_MS * 1000; binary(wireFrame(box.needKey, box.sentUs)); box.needKey = false; box.frames++; }
  }, 4);
  box.markTimer = setInterval(() => say({ type: 'mark', mark: ++box.mark }), 200);
}
await new Promise(ok => server.listen(0, '127.0.0.1', ok));
const base = `http://127.0.0.1:${server.address().port}/`;

const browser = await chromium.launch({ executablePath: process.env.CHROME,
  args: ['--no-sandbox', '--force-device-scale-factor=1.53', '--window-size=771,686', '--enable-precise-memory-info', '--js-flags=--expose-gc'] });
const ctx = await browser.newContext({ viewport: null, locale: 'zh-CN', colorScheme: 'dark' });
const page = await ctx.newPage();
await page.addInitScript(() => {
  try { localStorage.setItem('f50-night-mode', 'night'); } catch { /* no storage */ }
  class Decoder {
    static isConfigSupported() { return Promise.resolve({ supported: true }); }
    constructor(callbacks) { this.callbacks = callbacks; this.state = 'unconfigured'; this.decodeQueueSize = 0; }
    configure(config) { this.state = 'configured'; this.w = config.codedWidth; this.h = config.codedHeight; this.picture = null; }
    decode(chunk) {
      if (!this.picture) {
        const c = new OffscreenCanvas(this.w, this.h), g = c.getContext('2d', { alpha: false });
        g.fillStyle = '#234'; g.fillRect(0, 0, this.w, this.h); g.fillStyle = '#9cf'; for (let x = 0; x < this.w; x += 64) g.fillRect(x, 0, 24, this.h);
        c.displayWidth = this.w; c.displayHeight = this.h; c.close = () => {}; this.picture = c;
      }
      const picture = this.picture; picture.timestamp = chunk.timestamp;
      window.__decoded = (window.__decoded ?? 0) + 1;
      queueMicrotask(() => { if (this.state === 'configured') this.callbacks.output(picture); });
    }
    reset() { this.state = 'unconfigured'; }
    close() { this.state = 'closed'; }
  }
  window.VideoDecoder = Decoder;
  window.EncodedVideoChunk = class { constructor(init) { Object.assign(this, init); } };
});
const errors = []; page.on('pageerror', e => errors.push(e.message));
page.on('console', m => { if (m.type() === 'error') errors.push(`console: ${m.text()}`); });
await page.goto(`${base}index.html`);
const cdp = await ctx.newCDPSession(page);
await cdp.send('Performance.enable'); await cdp.send('HeapProfiler.enable');
async function census(tag) {
  await cdp.send('HeapProfiler.collectGarbage'); await sleep(150); await cdp.send('HeapProfiler.collectGarbage');
  const m = Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(x => [x.name, x.value]));
  const decoded = await page.evaluate(() => window.__decoded ?? 0);
  const row = { tag, heapKB: Math.round(m.JSHeapUsedSize / 1024), nodes: m.Nodes, listeners: m.JSEventListeners, docs: m.Documents, script: m.ScriptDuration, task: m.TaskDuration,
    layouts: m.LayoutCount, styles: m.RecalcStyleCount, decoded, frames: box.frames, at: performance.now() };
  console.log(JSON.stringify(row)); return row;
}
function cost(a, b, what) {
  const frames = b.decoded - a.decoded, wall = (b.at - a.at) / 1000;
  console.log(`${what}: ${frames} frames in ${wall.toFixed(1)} s (${(frames / wall).toFixed(1)}/s), script ${((b.script - a.script) * 1000 / frames).toFixed(3)} ms a frame, all tasks ${((b.task - a.task) * 1000 / frames).toFixed(3)} ms a frame, `
    + `main thread busy ${(100 * (b.task - a.task) / wall).toFixed(1)} %, layouts ${b.layouts - a.layouts}, style recalcs ${b.styles - a.styles}, heap ${b.heapKB - a.heapKB} kB, nodes ${b.nodes - a.nodes}, listeners ${b.listeners - a.listeners}`);
  assert.ok(frames > wall * 1000 / FRAME_MS * 0.9, `${what}: every frame reached the decoder`);
  assert.ok(b.styles - a.styles <= frames / 20, `${what}: no style work for a frame`);
  assert.ok(b.layouts - a.layouts <= 2 + wall, `${what}: no layout for a frame`);
}
await page.waitForFunction(() => document.getElementById('app')?.dataset.live === 'true' || (window.__decoded ?? 0) > 30, null, { timeout: 15000 });
await sleep(5000);
const a0 = await census('steady start'); await sleep(STEADY_S * 1000); const a1 = await census('steady end'); cost(a0, a1, 'steady');

// the link cut by the box, the page comes back
for (let i = 0; i < CYCLES; i++) {
  for (const ws of [...sockets]) ws.socket.destroy();
  const before = await page.evaluate(() => window.__decoded ?? 0);
  await page.waitForFunction(n => (window.__decoded ?? 0) > n + 10, before, { timeout: 20000 });
}
const b1 = await census(`after ${CYCLES} link cuts`);
// sessions ending and coming back on one link
for (let i = 0; i < CYCLES; i++) {
  stopStream(); say({ type: 'session', sessionActive: false, restarting: i % 2 === 0 }); await sleep(120);
  say({ type: 'session', sessionActive: true }); startStream();
  const before = await page.evaluate(() => window.__decoded ?? 0);
  await page.waitForFunction(n => (window.__decoded ?? 0) > n + 10, before, { timeout: 20000 });
}
const c1 = await census(`after ${CYCLES} sessions`);
// the settings panel, its pages and a picker, opened and closed
for (let i = 0; i < CYCLES; i++) {
  await page.evaluate(() => document.getElementById('btn-settings').click()); await sleep(350);
  await page.click('[data-settings-page="display"]'); await page.click('[data-picker="ui-scale"]'); await sleep(250);
  await page.keyboard.press('Escape'); await sleep(250);
  await page.click('[data-settings-page="connection"]'); await sleep(100);
  await page.evaluate(() => document.getElementById('btn-close').click()); await sleep(350);
}
const d1 = await census(`after ${CYCLES} panel visits`);
// the debug lines on (they are written anew once a second), and a second steady stretch
await page.evaluate(() => document.getElementById('debug-hud-on').click());
await sleep(1500); const d2 = await census('debug lines on');
await sleep(STEADY_S * 1000); const e1 = await census('second steady end'); cost(d2, e1, 'second steady, debug lines on');
assert.ok(e1.heapKB - d2.heapKB < 1024, 'the second steady stretch keeps what it had');
assert.ok(e1.nodes - a0.nodes < 60 && e1.listeners - a0.listeners < 40, 'the panel is built once, not once a visit');
assert.ok(e1.heapKB - a0.heapKB < 6 * 1024, 'the whole run holds a few megabytes at most');
console.log(`whole run: heap ${e1.heapKB - a0.heapKB} kB, nodes ${e1.nodes - a0.nodes}, listeners ${e1.listeners - a0.listeners}; box heard ${box.texts} texts, ${box.acks} acks of ${box.mark} marks, ${box.keyReqs} key frame requests`);
console.log('asked:', JSON.stringify(Object.fromEntries(asked)));
assert.deepEqual(errors, [], 'no script error');
console.log('Soak passed.');
await browser.close(); server.close(); for (const ws of sockets) ws.socket.destroy(); process.exit(0);
