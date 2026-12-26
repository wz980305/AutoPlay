// The page while there is no CarPlay (review 2026-12-27): the built page (dist/) in a real Chromium against a small box of
// its own, with a real web server and WebSocket that can be switched off, hang, be upgraded and be reset. It asks for an
// iPhone when somebody looks at it, says what the box said goodbye for, opens out of the browser's keeping before the
// box answers, and never needs a hand to load it again.
//
//   npm run build:offline
//   CHROME=<path to a Chromium> node scripts/check-wait.mjs     # needs playwright-core; about 1 minute
import { createHash } from 'node:crypto';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const DIST = resolve(fileURLToPath(new URL('.', import.meta.url)), '../dist');
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };
let chromium;
try { ({ chromium } = await import('playwright-core')); }
catch { ({ chromium } = await import('playwright')); }
const sleep = ms => new Promise(ok => setTimeout(ok, ms));
async function within(ms, test) {
  const start = Date.now();
  for (;;) { try { if (await test()) return Date.now() - start; } catch { /* the page is loading again */ } if (Date.now() - start > ms) return null; await sleep(50); }
}

/** A box: its page, its access file and the viewer channel, no more. */
class Box {
  token = '0123456789abcdef0123456789abcdef'; port = 0; links = new Set(); heard = []; stats = []; asked = []; hangs = false; access = true; note = { phones: 1 };
  /** The page as another version of AutoPlay would serve it, and whether this version knows the worker. */
  mark = ''; worker = true;
  async on() {
    this.server = createServer((req, res) => void this.serve(req, res)); this.sockets = new Set();
    this.server.on('connection', s => { this.sockets.add(s); s.on('close', () => this.sockets.delete(s)); s.on('error', () => {}); });
    this.server.on('upgrade', (req, socket) => this.open(req, socket));
    await new Promise((ok, no) => { this.server.once('error', no); this.server.listen(this.port, '127.0.0.1', ok); }); this.port = this.server.address().port;
  }
  async off() { for (const s of this.sockets) s.destroy(); await new Promise(ok => this.server.close(ok)); }
  async serve(req, res) {
    const path = new URL(req.url, 'http://x').pathname; this.asked.push(path);
    if (this.hangs) return;   // the car has a route to an address where nobody is yet
    if (path === '/receiver-access.json') { res.writeHead(this.access ? 200 : 403, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }); res.end(this.access ? JSON.stringify({ token: this.token, settingsPort: 18080 }) : '{}'); return; }
    if (path === '/api/display') { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(req.method === 'POST' ? { ok: true } : { width: 774, height: 602, fps: 30, uiScale: 100, hevc: false })); return; }
    const known = path !== '/' && (this.worker || path !== '/sw.js');
    let body, name = known ? path : '/index.html';
    try { body = await readFile(join(DIST, name)); } catch { name = '/index.html'; body = await readFile(join(DIST, name)); }   // as WebHub: any other path is the page
    if (name === '/index.html') body = Buffer.from(String(body).replace('</body>', `<!-- ${this.mark} --></body>`));
    res.writeHead(200, { 'Content-Type': TYPES[extname(name)] ?? 'application/octet-stream', ...(path.startsWith('/assets/') ? {} : { 'Cache-Control': 'no-cache' }) }); res.end(body);
  }
  open(req, socket) {
    if (this.hangs) return;
    const key = createHash('sha1').update(req.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${key}\r\n\r\n`);
    const send = (op, body) => { if (!socket.destroyed) socket.write(Buffer.concat([body.length < 126 ? Buffer.from([0x80 | op, body.length]) : Buffer.from([0x80 | op, 126, body.length >> 8, body.length & 255]), body])); };
    const link = { url: req.url, say: message => send(1, Buffer.from(JSON.stringify(message))), end: code => { send(8, Buffer.from([code >> 8, code & 255])); socket.end(); } };
    if (new URL(req.url, 'http://x').searchParams.get('token') !== this.token) { link.end(1008); return; }
    this.links.add(link); socket.on('close', () => { this.links.delete(link); clearInterval(marks); });
    let buffer = Buffer.alloc(0), mark = 0;
    const marks = setInterval(() => link.say({ type: 'mark', mark: ++mark }), 200);
    socket.on('data', data => {
      buffer = Buffer.concat([buffer, data]);
      for (;;) {
        if (buffer.length < 6) return;
        let length = buffer[1] & 127, at = 2; if (length === 126) { length = buffer.readUInt16BE(2); at = 4; }
        if (buffer.length < at + 4 + length) return;
        const mask = buffer.subarray(at, at + 4), body = Buffer.from(buffer.subarray(at + 4, at + 4 + length)); for (let i = 0; i < body.length; i++) body[i] ^= mask[i % 4];
        if ((buffer[0] & 15) === 1) { const m = JSON.parse(body); if (m.type === 'invite') this.heard.push(m); if (m.type === 'stats' && m.stats.ev) this.stats.push(m.stats); } else if ((buffer[0] & 15) === 8) socket.end();
        buffer = buffer.subarray(at + 4 + length);
      }
    });
    link.say({ type: 'hello', sessionActive: false, deviceName: 'AutoPlay', box: this.note });
  }
  say(message) { for (const link of this.links) link.say(message); }
}
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox'] });
async function visitor() {
  const ctx = await browser.newContext({ viewport: { width: 773, height: 601 }, locale: 'zh-CN', colorScheme: 'dark' });
  await ctx.addInitScript(() => { if (typeof VideoDecoder !== 'undefined') VideoDecoder.isConfigSupported = () => Promise.resolve({ supported: true }); });
  return ctx;
}
const shown = page => page.evaluate(() => ({ state: document.getElementById('app')?.dataset.state, title: document.getElementById('connection-text')?.textContent, hint: document.getElementById('connection-hint')?.textContent,
  call: document.getElementById('btn-call')?.disabled, reload: !document.getElementById('btn-reload')?.hidden, at: Math.round(performance.now()) }));
const STARTING = '盒子正在启动，或车机尚未连上 AutoPlay 热点。';
const seconds = ms => ms === null ? 'never' : `${(ms / 1000).toFixed(1)} s`;

{ // 1. Who is asked for, and when.
  const box = new Box(), ctx = await visitor(), page = await ctx.newPage(); await box.on();
  await page.goto(`http://127.0.0.1:${box.port}/`);
  assert.notEqual(await within(4000, () => box.heard.length === 1), null, 'a page somebody has opened asks for an iPhone');
  assert.deepEqual(box.heard[0], { type: 'invite' });
  assert.equal(new URL([...box.links][0].url, 'http://x').searchParams.get('phone'), null, 'a car is no phone');
  box.say({ type: 'box', box: { phones: 1, phone: '小王的 iPhone', why: 'absent' } });
  assert.notEqual(await within(1000, async () => (await shown(page)).hint === '没有找到「小王的 iPhone」，请确认它的蓝牙已打开。'), null);
  await page.click('#btn-call');
  const s = await shown(page);
  assert.equal(s.call, true, 'the row answers the finger at once'); assert.notEqual(await within(1000, () => box.heard.length === 2), null); assert.deepEqual(box.heard[1], { type: 'invite', tapped: true });
  // Away and back: asked again. A page that just stands there asks for nobody. The box's log hears how long they waited.
  box.say({ type: 'box', box: { phones: 1, phone: '小王的 iPhone', why: 'wifi' } }); await sleep(200);
  const look = hidden => page.evaluate(h => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => h }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);
  await look(true); await sleep(300); await look(false);
  assert.notEqual(await within(1500, () => box.heard.length === 3), null, 'shown again');
  const said = ev => box.stats.findLast(s => s.ev === ev);
  assert.ok(said(11)?.first === 1 && said(11).kept === 0 && said(11).downMs > 0, `the first link: ${JSON.stringify(said(11))}`);
  assert.ok(said(19)?.why === 3 && said(19).phones === 1 && said(19).waitMs > 500, `left without CarPlay: ${JSON.stringify(said(19))}`);
  await sleep(2500); assert.equal(box.heard.length, 3);
  // CarPlay is up: nobody is asked for, and the wait is over.
  box.say({ type: 'session', sessionActive: true }); await sleep(200); assert.ok(said(18)?.waitMs > 2000, `after a wait: ${JSON.stringify(said(18))}`); await look(true); await look(false); await sleep(400);
  assert.equal(box.heard.length, 3);
  console.log('an iPhone is asked for when the page opens, comes back or is tapped, and only then');
  // 2. Goodbye: an upgrade is no box to look after.
  box.say({ type: 'session', sessionActive: false }); box.say({ type: 'bye', box: { phones: 1, update: 'installing' } }); await sleep(200); await box.off();
  assert.notEqual(await within(3000, async () => (await shown(page)).title === '正在升级 AutoPlay'), null, `the page says ${(await shown(page)).title}`);
  await sleep(3500); assert.equal((await shown(page)).hint, '升级完成后，CarPlay 会自动恢复。');
  await box.on(); const back = await within(8000, async () => (await shown(page)).state === 'waiting');
  console.log(`an upgrade is said as one, and the page is back ${seconds(back)} after the box`);
  assert.notEqual(back, null);
  // 3. A box that goes without a word: what is probably going on first, not a box to check.
  await box.off(); assert.notEqual(await within(3000, async () => (await shown(page)).state === 'reconnecting'), null);
  assert.notEqual(await within(5000, async () => (await shown(page)).hint === STARTING), null, `it says ${(await shown(page)).hint}`);
  await ctx.close();
}
{ // 4. Opened before the box answers: out of the browser's keeping, and connected as soon as the box is there.
  const box = new Box(), ctx = await visitor(); let page = await ctx.newPage(); await box.on(); const url = `http://127.0.0.1:${box.port}/`;
  await page.goto(url); await within(4000, async () => (await shown(page)).state === 'waiting');
  const kept = await within(20000, () => page.evaluate(async () => !!(await (await caches.open('autoplay-page-1')).match('/'))));
  assert.notEqual(kept, null, 'the page was not kept');
  const files = await page.evaluate(async () => (await (await caches.open('autoplay-page-1')).keys()).map(r => new URL(r.url).pathname));
  assert.ok(files.length >= 5 && !files.some(f => /access|api/.test(f)), `kept: ${files}`);
  await page.close(); await box.off(); page = await ctx.newPage();
  const start = Date.now(); await page.goto(url);
  assert.notEqual(await within(6000, async () => (await shown(page)).state === 'connecting' || (await shown(page)).state === 'reconnecting'), null, 'no page of ours');
  const opened = Date.now() - start;
  assert.notEqual(await within(5000, async () => (await shown(page)).hint === STARTING), null, `it says ${(await shown(page)).hint}`); assert.equal((await shown(page)).reload, false);
  await box.on(); const joined = await within(8000, async () => (await shown(page)).state === 'waiting');
  console.log(`no box: our page after ${seconds(opened)}; waiting for the iPhone ${seconds(joined)} after the box is there`);
  assert.notEqual(joined, null); assert.ok(box.heard.length > 0, 'and the iPhone is asked for');
  assert.notEqual(await within(1000, () => box.stats.some(s => s.ev === 11 && s.first === 1 && s.kept === 1 && s.downMs > 1000)), null, `the log does not say how long: ${JSON.stringify(box.stats)}`);
  // An address where nobody answers at all, as from the car's own mobile network.
  await page.close(); box.hangs = true; page = await ctx.newPage(); const began = Date.now(); await page.goto(url);
  assert.notEqual(await within(6000, async () => /ing$/.test((await shown(page)).state)), null); console.log(`  an address that does not answer: after ${seconds(Date.now() - began)}`);
  assert.ok(Date.now() - began < 7000); box.hangs = false; for (const s of box.sockets) s.destroy();
  assert.notEqual(await within(8000, async () => (await shown(page)).state === 'waiting'), null);
  // The box is always asked first: another version of the page is the one that shows, with a worker or without.
  for (const [mark, worker] of [['another version', true], ['an older one', false]]) {
    box.mark = mark; box.worker = worker; await page.goto(url); await within(4000, async () => (await shown(page)).state === 'waiting');
    assert.ok((await page.content()).includes(mark), `${mark}: the page is the box's`);
  }
  console.log('  another version of the box: its own page shows at once');
  // 5. Reset meanwhile: the token this browser kept is no longer the box's.
  box.token = 'fedcba9876543210fedcba9876543210'; for (const link of [...box.links]) link.end(1008);
  assert.notEqual(await within(8000, async () => [...box.links].some(l => l.url.includes(box.token))), null, 'the page did not take the new token');
  console.log('  a box that was reset: the page takes its new token by itself');
  await ctx.close(); await box.off();
}
{ // 6. A browser that has never met the box, while the box does not hand out its token yet.
  const box = new Box(), ctx = await visitor(), page = await ctx.newPage(); box.access = false; await box.on();
  await page.goto(`http://127.0.0.1:${box.port}/`);
  assert.notEqual(await within(5000, async () => (await shown(page)).state === 'access'), null); assert.equal((await shown(page)).reload, true);
  box.access = true; const took = await within(9000, async () => (await shown(page)).state === 'waiting');
  console.log(`no token yet: connected ${seconds(took)} after the box hands it out, without a tap`); assert.notEqual(took, null);
  await ctx.close(); await box.off();
}
await browser.close();
console.log('Wait checks passed.');
