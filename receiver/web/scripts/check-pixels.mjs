// The picture pixel for pixel, CarPlay told the window's real width, and each freeze counted on its side
// (2026-12-15, docs/TESLA.md sections 8 and 9): the built page (dist/) in a real Chromium whose window is the Tesla's,
// 773x601 CSS px at a device scale of 1.53, against a mock box. No box, iPhone or car is needed.
//
//   npm run build:offline
//   CHROME=<path to a Chromium> node scripts/check-pixels.mjs [out-dir]     # needs playwright-core
//
// What is real: the page as built, the browser's layout at a fractional device scale (--force-device-scale-factor: the
// device-pixel box a ResizeObserver reports is the real one, which Playwright's own deviceScaleFactor emulation does
// not give), the screenshot in device pixels. What is mocked: the box's HTTP answers and WebSocket, and the decoder,
// which draws one-pixel black and white columns at the stream's size (a headless Chromium decodes no H.264): a column
// that reaches the screen as drawn was not resampled.
import { mkdirSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const here = fileURLToPath(new URL('.', import.meta.url));
const OUT = process.argv[2] ? resolve(process.argv[2]) : null; if (OUT) mkdirSync(OUT, { recursive: true });
const DIST = resolve(here, '../dist');
const TOKEN = '0123456789abcdef0123456789abcdef';
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml' };
const FRAME_MS = 27;   // the iPhone's pace on the drive of 2026-12-13: about 37 frames a second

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
async function until(what, test, ms = 8000) {
  const end = Date.now() + ms;
  for (;;) { const value = await test(); if (value) return value; if (Date.now() > end) throw new Error(`timed out: ${what}`); await sleep(50); }
}

/** A browser with one window at device scale `dsf`, and the page under test in it. `want` (optional) is the window's
 *  size in device pixels: the outer size that gives it is found by asking the page itself (a headless window is a
 *  few px narrower and some 85 px taller than its inside, and a second tab's is not the first's). */
async function windowed(dsf, w, h, want) {
  let outer = [w - 2, h + 85];
  for (let attempt = 0; attempt < 8; attempt++) {
    const browser = await chromium.launch({ executablePath: process.env.CHROME,
      args: ['--no-sandbox', `--force-device-scale-factor=${dsf}`, `--window-size=${outer[0]},${outer[1]}`] });
    const ctx = await browser.newContext({ viewport: null, locale: 'zh-CN', colorScheme: 'dark' });
    const reader = await ctx.newPage(); await reader.goto('about:blank');
    const page = await ctx.newPage(); await page.goto('about:blank');
    const box = await page.evaluate(() => new Promise(ok => {
      const all = document.createElement('div'); all.style.cssText = 'position:fixed;top:0;right:0;bottom:0;left:0'; document.body.append(all);
      new ResizeObserver(entries => { const s = entries[0].devicePixelContentBoxSize[0]; ok([s.inlineSize, s.blockSize]); }).observe(all, { box: 'device-pixel-content-box' });
    }));
    if (!want || (box[0] === want[0] && box[1] === want[1])) return { browser, ctx, page, reader, box };
    await browser.close();
    const step = (wanted, got) => wanted === got ? 0 : Math.sign(wanted - got) * Math.max(1, Math.round(Math.abs(wanted - got) / dsf));
    outer = [outer[0] + step(want[0], box[0]), outer[1] + step(want[1], box[1])];
  }
  throw new Error(`no window of ${want} device px at ${dsf}`);
}

function wireConfig(width, height) {
  const b = Buffer.alloc(11); b[0] = 1; b[1] = 110; b[2] = 1; b.writeUInt32LE(width, 3); b.writeUInt32LE(height, 7); return b;
}
function wireFrame(keyframe, sentUs, afterHold = false, afterPause = false) {
  const b = Buffer.alloc(11 + 64); b[0] = 2; b[1] = 110; b[2] = (keyframe ? 1 : 0) | (afterHold ? 2 : 0) | (afterPause ? 4 : 0);
  b.writeBigUInt64LE(BigInt(Math.round(sentUs)), 3); b.fill(7, 11); return b;
}

/** The page in a window of the given shape with a mock box behind it. The box holds `display` as its own; a POST of
 *  a new display waits for `release()`, is answered, and CarPlay comes back with the new stream as the box does it. */
async function open({ w, h, dsf, want, fast, display }) {
  const { browser, ctx, page, reader } = await windowed(dsf, w, h, want);
  await page.addInitScript(opts => {
    try { localStorage.setItem('f50-night-mode', 'night'); if (opts.fast) localStorage.setItem('f50-fast-decoder', '1'); } catch { /* no storage */ }
    // The decoder: every frame is the stream's size, one-pixel columns (black on even x) in the upper half, the
    // stream's last column and last row marked in the lower half.
    class Decoder {
      static isConfigSupported() { return Promise.resolve({ supported: true }); }
      constructor(callbacks) { this.callbacks = callbacks; this.state = 'unconfigured'; this.decodeQueueSize = 0; }
      configure(config) { this.state = 'configured'; this.w = config.codedWidth; this.h = config.codedHeight; this.picture = null; }
      decode(chunk) {
        if (!this.picture) {
          const c = new OffscreenCanvas(this.w, this.h), g = c.getContext('2d', { alpha: false }), half = Math.floor(this.h / 2);
          g.fillStyle = '#fff'; g.fillRect(0, 0, this.w, this.h); g.fillStyle = '#000';
          for (let x = 0; x < this.w; x += 2) g.fillRect(x, 0, 1, half);
          g.fillRect(this.w - 1, half, 1, this.h - half); g.fillRect(0, this.h - 1, this.w, 1);
          c.displayWidth = this.w; c.displayHeight = this.h; c.close = () => {};
          this.picture = c;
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
  }, { fast });
  const box = { display: { areas: [], area: 0, ...display }, posts: [], sent: [], sockets: [], hold: null, timer: null, sentUs: 5_000_000, needKey: true,
    lateMs: 0, queue: [] };
  await ctx.route('**/receiver-access.json', r => r.fulfill({ json: { token: TOKEN, settingsPort: 18080 } }));
  await ctx.route('**/api/display*', async r => {
    if (r.request().method() !== 'POST') { await r.fulfill({ json: box.display }); return; }
    const body = r.request().postDataJSON(); box.posts.push(body);
    if (box.hold) await box.hold;
    const { defer, reason, pending, widthMm, carLocation, carLocationDatum, ...told } = body;
    box.display = { ...box.display, ...told };
    await r.fulfill({ json: { ok: true } });
    // As the box does it: the session ends for the new display and the iPhone comes straight back with it.
    stopStream(); say({ type: 'session', sessionActive: false, restarting: true });
    setTimeout(() => { say({ type: 'session', sessionActive: true }); startStream(); }, 400);
  });
  const say = message => { for (const ws of box.sockets) ws.send(JSON.stringify(message)); };
  const binary = bytes => { for (const ws of box.sockets) ws.send(bytes); };
  function stopStream() { clearInterval(box.timer); box.timer = null; }
  // sentUs is the box's own clock at the moment it passes a frame on.
  function run() {
    box.timer = setInterval(() => {
      box.sentUs += FRAME_MS * 1000;
      const frame = wireFrame(box.needKey, box.sentUs, false, box.pauseNext); box.needKey = false; box.pauseNext = false;
      // The link holding frames back: the box sent them on time, they arrive together afterwards.
      if (box.lateMs > 0) { box.lateMs -= FRAME_MS; box.queue.push(frame); return; }
      for (const late of box.queue.splice(0)) binary(late);
      binary(frame);
    }, FRAME_MS);
  }
  function startStream() { stopStream(); box.needKey = true; binary(wireConfig(box.display.width, box.display.height)); run(); }
  /** Nothing reaches the box for `ms`, and its clock runs on. `own`: the iPhone made nothing new (its own frame times
   *  have the gap), which the box says on the next frame (1.8.2); otherwise the frames were made and came late. */
  async function phonePause(ms, own = true) { stopStream(); await sleep(ms); box.sentUs += ms * 1000; box.pauseNext = own; run(); }
  /** The link from the box to the page holds frames back for `ms`. */
  function linkHold(ms) { box.lateMs = ms; }
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.routeWebSocket(/\/ws/, ws => {
    box.sockets.push(ws);
    ws.onMessage(text => {
      let message; try { message = JSON.parse(text); } catch { return; }
      if (message.type === 'ping') { ws.send(JSON.stringify({ type: 'pong' })); return; }
      if (message.type === 'keyframe') { box.needKey = true; return; }
      box.sent.push(message);
    });
    ws.send(JSON.stringify({ type: 'hello', sessionActive: true, deviceName: 'iPhone' }));
    startStream();
  });
  await page.goto(`${base}index.html`);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Performance.enable');
  /** What the page has done so far: frames handed to the decoder, and the browser's own counts of style and layout work. */
  async function work() {
    const m = Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(x => [x.name, x.value]));
    return { frames: await page.evaluate(() => window.__decoded ?? 0), styles: m.RecalcStyleCount, layouts: m.LayoutCount };
  }
  /** What the page laid out, and what reached the screen: the row 100 device px down, as grey levels. */
  async function measure(tag) {
    await page.bringToFront();
    const layout = await page.evaluate(() => new Promise(ok => {
      const container = document.getElementById('screen-container'), surface = document.getElementById('surface'), canvas = document.getElementById('screen');
      const seen = {};
      const done = () => { if (seen.container && seen.canvas) ok({ exact: container.classList.contains('exact'), dpr: devicePixelRatio,
        css: [container.clientWidth, container.clientHeight], box: seen.container, stream: [canvas.width, canvas.height], shown: seen.canvas,
        surface: [surface.style.width, surface.style.height], live: document.getElementById('app').dataset.live }); };
      for (const [name, element] of [['container', container], ['canvas', canvas]])
        new ResizeObserver((entries, observer) => { const s = entries[0].devicePixelContentBoxSize[0]; seen[name] = [s.inlineSize, s.blockSize]; observer.disconnect(); done(); })
          .observe(element, { box: 'device-pixel-content-box' });
    }));
    const shot = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
    if (OUT) writeFileSync(join(OUT, `${tag}.png`), Buffer.from(shot.data, 'base64'));
    const row = await reader.evaluate(async data => {
      const image = new Image(); image.src = `data:image/png;base64,${data}`; await image.decode();
      const c = new OffscreenCanvas(image.width, image.height), g = c.getContext('2d'); g.drawImage(image, 0, 0);
      const px = g.getImageData(0, 100, image.width, 1).data, low = g.getImageData(0, image.height - 60, image.width, 1).data;
      return { width: image.width, height: image.height, grey: Array.from({ length: image.width }, (_, x) => px[x * 4]),
        lastColumns: Array.from({ length: 4 }, (_, i) => low[(image.width - 4 + i) * 4]) };
    }, shot.data);
    const across = Math.min(row.width, layout.box[0]);
    const asDrawn = row.grey.slice(0, across).filter((v, x) => v === (x % 2 === 0 ? 0 : 255)).length;
    const mid = row.grey.slice(Math.floor(across / 2) - 20, Math.floor(across / 2) + 20);
    const midContrast = Math.max(...mid.slice(1).map((v, i) => Math.abs(v - mid[i])));
    return { ...layout, screenshot: [row.width, row.height], asDrawn, across, midContrast, lastColumns: row.lastColumns };
  }
  const live = () => until('a picture', () => page.evaluate(() => document.getElementById('app').dataset.live === 'true'));
  /** Ends this window: the mock stream's timer would keep this script alive. */
  const close = async () => { stopStream(); await browser.close(); };
  return { page, box, errors, measure, work, live, say, phonePause, linkHold, close };
}

const results = [];
const note = (name, value) => { results.push([name, value]); console.log(`  ${name}: ${typeof value === 'string' ? value : JSON.stringify(value)}`); };

// 1. A Tesla whose browser has proven a fast decoder, the box as 1.8.0 left it (1182 x 920, no width).
{
  console.log('Tesla window 773x601 at 1.53, fast decoder, box as 1.8.0 left it');
  let release; const hold = new Promise(ok => { release = ok; });
  const t = await open({ w: 773, h: 601, dsf: 1.53, want: [1183, 920], fast: true, display: { width: 1182, height: 920, fps: 60, uiScale: 100, hevc: true } });
  t.box.hold = hold;
  await t.live();
  const before = await t.measure('tesla-1182-stretched');
  note('1.8.0 stream on this window', { stream: before.stream, window: before.box, shown: before.shown, exact: before.exact, asDrawn: `${before.asDrawn} of ${before.across}`, midContrast: before.midContrast });
  assert.deepEqual(before.box, [1183, 920], 'the Tesla window in device pixels');
  assert.equal(before.exact, false, 'a 1182-px stream is stretched over 1183 px');
  assert.ok(before.asDrawn < 100, 'and resampled in nearly every column');
  const asked = await until('the page asking for a new display', () => t.box.posts[0], 6000);
  note('asked of the box', asked);
  assert.deepEqual([asked.width, asked.height, asked.realWidthMm], [1184, 920, 205], 'the window in device pixels, even, and its width in mm');
  assert.deepEqual([asked.areas, asked.area, asked.fps, asked.uiScale, asked.hevc], [[], 0, 60, 100, true], 'everything else as the box had it');
  assert.equal(asked.defer, false, 'a new size cannot wait');
  release();
  await until('the new stream', () => t.page.evaluate(() => document.getElementById('screen').width === 1184));
  await t.live(); await sleep(300);
  const after = await t.measure('tesla-1184-exact');
  note('new stream on this window', { stream: after.stream, shown: after.shown, exact: after.exact, surface: after.surface, asDrawn: `${after.asDrawn} of ${after.across}`, midContrast: after.midContrast, lastColumns: after.lastColumns });
  assert.equal(after.exact, true);
  assert.deepEqual(after.shown, [1184, 920], 'one stream pixel per device pixel');
  assert.equal(after.asDrawn, 1183, 'every column of the window as drawn');
  assert.equal(after.midContrast, 255);
  assert.deepEqual(after.screenshot, [1183, 920]);
  assert.equal(after.lastColumns[3], 255, 'the stream\'s extra column (black) is outside the window');
  assert.equal(t.box.posts.length, 1, 'asked once');
  await sleep(2500);
  assert.equal(t.box.posts.length, 1, 'and not again for the same window');

  // A steady picture is drawn and nothing else (review 2026-12-25). Until 1.8.3 the page wrote the waiting screen's `hidden` again
  // for every frame, and the browser worked out the page's styles anew each time: one recalculation a frame, more
  // than half of what the main thread did for it.
  const w0 = await t.work(); await sleep(2000); const w1 = await t.work();
  const steady = { frames: w1.frames - w0.frames, styleRecalculations: w1.styles - w0.styles, layouts: w1.layouts - w0.layouts };
  note('two seconds of a steady picture', steady);
  assert.ok(steady.frames > 50, 'frames flowed');
  assert.ok(steady.styleRecalculations <= 6, 'no style work for a frame');
  assert.ok(steady.layouts <= 2, 'and no layout');

  // A touch lands on the stream pixel under the finger: device pixel = CSS px x 1.53, of 1184 x 920.
  t.box.sent.length = 0;
  for (const [x, y] of [[100, 100], [386.5, 300.5], [772, 600]]) { await t.page.mouse.move(x, y); await t.page.mouse.down(); await sleep(60); await t.page.mouse.up(); await sleep(60); }
  const downs = t.box.sent.filter(m => m.type === 'touch').flatMap(m => m.contacts ?? []);
  const points = [...new Map(downs.map(c => [`${c.x.toFixed(4)},${c.y.toFixed(4)}`, c])).values()].map(c => [c.x * 1184, c.y * 920]);
  note('touches in stream pixels', points.map(p => p.map(v => Math.round(v * 10) / 10)));
  for (const [i, [x, y]] of [[100, 100], [386.5, 300.5], [772, 600]].entries()) {
    assert.ok(Math.abs(points[i][0] - x * 1.53) < 0.75 && Math.abs(points[i][1] - y * 1.53) < 0.75, `touch ${i} lands under the finger`);
  }

  // Freezes (1.8.2): the iPhone makes nothing new for 330 ms (the box says so on the next frame: no freeze), then its
  // frames reach the box 330 ms late (a freeze on the iPhone's side), then the link holds frames back 330 ms (the box
  // sent on time, they arrive together). A report covers ten seconds: the three may fall in two of them.
  // Holes (1.8.6): the same two delays at 145 ms are too short for a freeze and are counted apart, each on its side.
  // The iPhone having nothing new for as long is no hole.
  // Every finger put down is counted as well, timed or not: the three touches above, on a picture that moves (none of
  // them can be timed). Those a report has told of already are taken before the list is emptied.
  const reports = () => t.box.sent.filter(m => m.type === 'stats' && m.stats?.fps !== undefined).map(m => m.stats);
  const total = key => reports().reduce((sum, r) => sum + (r[key] ?? 0), 0), most = key => Math.max(0, ...reports().map(r => r[key] ?? 0));
  const tapsBefore = total('taps');
  t.box.sent.length = 0; await sleep(700);
  await t.phonePause(330); await sleep(900);
  await t.phonePause(330, false); await sleep(900);
  t.linkHold(330); await sleep(1200);
  await t.phonePause(145, false); await sleep(900);
  t.linkHold(145); await sleep(1200);
  await t.phonePause(145); await sleep(900);
  await until('reports with the freezes', () => total('stalls') >= 2 && total('pauses') >= 1 && total('holes') >= 2 && tapsBefore + total('taps') >= 3, 24000);
  const s = { ...reports().at(-1), stalls: total('stalls'), stallsPhone: total('stallsPhone'), stallsLink: total('stallsLink'), pauses: total('pauses'),
    stallPhoneMs: most('stallPhoneMs'), stallLinkMs: most('stallLinkMs'), pauseMaxMs: most('pauseMaxMs'), stopped: total('stopped') };
  note('the page\'s report', { width: s.width, height: s.height, stalls: s.stalls, stallMaxMs: s.stallMaxMs, stallsPhone: s.stallsPhone, stallPhoneMs: s.stallPhoneMs, stallsLink: s.stallsLink, stallLinkMs: s.stallLinkMs, pauses: s.pauses, pauseMaxMs: s.pauseMaxMs, linkMaxMs: s.linkMaxMs, exact: s.exact, boxW: s.boxW, boxH: s.boxH });
  assert.deepEqual([s.width, s.height], [1184, 920]);
  assert.deepEqual([s.boxW, s.boxH, s.exact], [1183, 920, 1], 'the report says what the window is and that the picture is pixel for pixel');
  assert.deepEqual([s.stalls, s.stallsPhone, s.stallsLink, s.pauses, s.stopped], [2, 1, 1, 1, 0], 'one freeze on each side; the iPhone\'s own pause is none');
  assert.ok(s.stallPhoneMs > 280 && s.stallPhoneMs < 480 && s.stallLinkMs > 250 && s.stallLinkMs < 480, 'each about 330 ms');
  assert.ok(s.pauseMaxMs > 280 && s.pauseMaxMs < 480, 'the pause about 330 ms');
  note('holes and touches', { holes: total('holes'), holesLink: total('holesLink'), holeMaxMs: most('holeMaxMs'), taps: tapsBefore + total('taps'), touches: total('touches'), dark: s.dark, night: s.night });
  assert.deepEqual([total('holes'), total('holesLink')], [2, 1], 'two holes, one of them on the way to the page; the iPhone\'s own short pause is none');
  assert.ok(most('holeMaxMs') > 125 && most('holeMaxMs') < 250, 'each about 145 ms and what the browser adds');
  assert.equal(tapsBefore + total('taps'), 3, 'every finger put down is counted');
  assert.equal(total('touches'), 0, 'and none is timed on a picture that moves');
  assert.ok(reports().every(r => [0, 1].includes(r.dark) && [0, 1].includes(r.night)), 'each report says what the browser and the page hold of day and night');
  assert.ok(reports().length >= 2 && reports().filter(r => 'navStartMs' in r).length <= Math.ceil(reports().length / 6), 'the start-up times are not repeated in every report');
  assert.deepEqual(t.errors, [], 'no script error');
  await t.close();
}

// 2. The same car on its first visit: the decoder is not proven yet, so the stream is the CSS size, scaled up.
{
  console.log('Tesla window, first visit (decoder not proven yet)');
  const t = await open({ w: 773, h: 601, dsf: 1.53, want: [1183, 920], fast: false, display: { width: 1182, height: 920, fps: 60, uiScale: 100, hevc: true } });
  const asked = await until('the page asking for a new display', () => t.box.posts[0], 6000);
  note('asked of the box', { width: asked.width, height: asked.height, realWidthMm: asked.realWidthMm });
  assert.deepEqual([asked.width, asked.height, asked.realWidthMm], [774, 602, 205]);
  await until('the new stream', () => t.page.evaluate(() => document.getElementById('screen').width === 774));
  await t.live(); await sleep(300);
  const first = await t.measure('tesla-774-scaled');
  note('shown', { stream: first.stream, shown: first.shown, exact: first.exact });
  assert.equal(first.exact, false, 'scaled up to the window');
  assert.deepEqual(first.shown, [1183, 920], 'filling it');
  assert.deepEqual(t.errors, []);
  await t.close();
}

// 3. Other windows and scales, as the browser makes them: exact wherever the stream may be the window's own pixels.
for (const [w, h, dsf] of [[1256, 706, 1.53], [1280, 720, 1], [1000, 640, 1.25], [901, 601, 1.5], [800, 600, 2], [640, 500, 1.53]]) {
  console.log(`window of about ${w}x${h} at ${dsf}`);
  const t = await open({ w, h, dsf, fast: true, display: { width: 640, height: 480, fps: 30, uiScale: 100, hevc: false } });
  const asked = await until('the page asking for a new display', () => t.box.posts[0], 6000);
  await until('the new stream', () => t.page.evaluate(width => document.getElementById('screen').width === width, asked.width));
  await t.live(); await sleep(300);
  const m = await t.measure(`window-${w}x${h}-at-${dsf}`);
  note('shown', { window: m.box, css: m.css, asked: [asked.width, asked.height, asked.realWidthMm], shown: m.shown, exact: m.exact, asDrawn: `${m.asDrawn} of ${m.across}` });
  assert.equal(asked.realWidthMm, Math.round(m.css[0] * 25.4 / 96), 'the window\'s width in mm');
  assert.ok(asked.width % 2 === 0 && asked.height % 2 === 0 && Math.max(asked.width, asked.height) <= 1920 && asked.width >= 720, 'a stream the box takes');
  // The window's own pixels fit a stream when it is at most 1920 long and at least 720 wide.
  const fits = Math.max(m.box[0], m.box[1]) <= 1919 && m.box[0] >= 719;
  assert.equal(m.exact, fits, fits ? 'shown pixel for pixel' : 'scaled to the window');
  if (fits) {
    assert.ok(asked.width - m.box[0] >= 0 && asked.width - m.box[0] <= 1 && asked.height - m.box[1] >= 0 && asked.height - m.box[1] <= 1, 'the window in device pixels, rounded up to even');
    assert.deepEqual(m.shown, [asked.width, asked.height]);
    assert.equal(m.asDrawn, m.across, 'every column as drawn');
  } else assert.deepEqual(m.shown, m.box, 'filling the window');
  assert.equal(t.box.posts.length, 1, 'asked once');
  assert.deepEqual(t.errors, []);
  await t.close();
}

server.close(); server.closeAllConnections?.();
console.log(`Pixel check passed: ${results.length} measurements; the Tesla window shows the stream one pixel per device pixel, touches land under the finger, freezes are counted on their side and the iPhone's own pauses are not, holes and every touch are counted.`);
