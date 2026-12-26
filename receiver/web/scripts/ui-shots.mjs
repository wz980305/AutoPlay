// Screenshots of the CarPlay page (dist/) and the box page at the Tesla browser's window shapes (1.2.0,
// docs/UI-1.2.0.md; 1.3.0, docs/UI-1.3.0.md; 1.5.0, docs/UI-1.5.0.md). Everything is served and mocked locally: no box,
// iPhone or car is needed.
//
//   npm run build:offline                                   # dist/
//   python3 ../../box/tools/render_settings_states.py out/box-states
//   node scripts/ui-shots.mjs out/ui-shots [viewer|waits|box|sizes|twins]   # needs playwright-core and a Chromium (CHROME=<path>)
//
// Shapes (docs/TESLA.md): the Tesla browser's window is about 773x601 CSS px at a device scale of about 1.53 (its
// borderless 1256x706 went with 「无边框模式」 in 1.6.6); a wide 560 px tall case stands in for a keyboard or a taller bar; 1920x1200 at 1.0 is
// the reference; the phone case is for the box page only (a pairing is also confirmed from a phone).
// The viewer's box link, display API and WebSocket are mocked; its H.264 support probe is forced to "supported" so a
// headless Chromium without a hardware decoder shows the page and not the browser check.
import { mkdirSync } from 'node:fs';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const OUT = resolve(process.argv[2] ?? 'out/ui-shots'); mkdirSync(OUT, { recursive: true });
const ONLY = process.argv[3] ?? '';
const want = part => !ONLY || ONLY === part;
const DIST = resolve(here, '../dist');
const BOX_STATES = resolve(process.env.BOX_STATES ?? 'out/box-states');
const TOKEN = '0123456789abcdef0123456789abcdef';
const SHAPES = [
  { w: 773, h: 601, dsf: 1.53, tag: 'tesla-window' },
  { w: 1256, h: 560, dsf: 1.53, tag: 'tesla-short' },
  { w: 1920, h: 1200, dsf: 1, tag: 'ref-1920' },
  { w: 390, h: 844, dsf: 3, tag: 'phone' },
];
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml' };

let chromium;
try { ({ chromium } = await import('playwright-core')); }
catch { ({ chromium } = await import('playwright')); }

function serve(dir) {
  const server = createServer(async (req, res) => {
    const path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    const file = join(dir, path === '/' ? 'index.html' : path);
    try { const body = await readFile(file); res.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream' }); res.end(body); }
    catch { res.writeHead(404); res.end('not found'); }
  });
  return new Promise(ok => server.listen(0, '127.0.0.1', () => ok({ server, url: `http://127.0.0.1:${server.address().port}/` })));
}

const dist = await serve(DIST);
const box = await serve(BOX_STATES);
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox'] });
const shot = async (page, name, vp) => { const file = `${OUT}/${vp.tag}-${name}.png`; await page.screenshot({ path: file }); console.log('  saved', file); };

async function viewer(vp, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: vp.dsf, locale: 'zh-CN', colorScheme: 'dark' });
  await ctx.addInitScript(() => { if (typeof VideoDecoder !== 'undefined') VideoDecoder.isConfigSupported = () => Promise.resolve({ supported: true }); });
  if (opts.lang) await ctx.addInitScript(lang => { try { localStorage.setItem('f50-language', lang); } catch { /* no storage */ } }, opts.lang);
  // The night mode decides the panel's colours since 1.5.0; left at "schedule" a run would depend on the time of day.
  await ctx.addInitScript(mode => { try { if (!localStorage.getItem('f50-night-mode')) localStorage.setItem('f50-night-mode', mode); } catch { /* no storage */ } }, opts.night ?? 'night');
  await ctx.route('**/receiver-access.json', r => r.fulfill({ json: { token: TOKEN, settingsPort: 18080 } }));
  // 「标准」 unless asked (1.8.2: the panel's size follows it, and the box page's twin is compared at the same one).
  await ctx.route('**/api/display*', r => r.request().method() === 'POST' ? r.fulfill({ json: { ok: true } })
    : r.fulfill({ json: { width: 1920, height: 1080, fps: 30, uiScale: opts.uiScale ?? 100, hevc: false } }));
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('  pageerror:', e.message));
  const sockets = []; const link = { down: false };
  await page.routeWebSocket(/\/ws/, ws => {
    if (link.down) { ws.close({ code: 1006, reason: 'box away' }); return; }
    sockets.push(ws); ws.send(JSON.stringify({ type: 'hello', sessionActive: false, deviceName: 'iPhone', ...(opts.note === null ? {} : { box: opts.note ?? { phones: 1 } }) }));
  });
  await page.goto(`${dist.url}index.html`); await page.waitForTimeout(600);
  return { ctx, page, sockets, link };
}
/** A painted picture without a decoder: a drawn canvas and the live state on #app. */
async function goLive(page) {
  await page.evaluate(() => {
    const canvas = document.getElementById('screen'); canvas.width = 1920; canvas.height = 1080;
    const c = canvas.getContext('2d'); const g = c.createLinearGradient(0, 0, 1920, 1080); g.addColorStop(0, '#1b2a34'); g.addColorStop(1, '#0e151a');
    c.fillStyle = g; c.fillRect(0, 0, 1920, 1080); c.fillStyle = 'rgba(0,0,0,.55)'; c.fillRect(0, 0, 150, 1080);
    for (let i = 0; i < 8; i++) { c.fillStyle = `hsl(${i * 45},60%,50%)`; c.beginPath(); c.roundRect(260 + (i % 4) * 180, 200 + Math.floor(i / 4) * 180, 140, 140, 30); c.fill(); }
    const app = document.getElementById('app'); app.dataset.state = 'live'; app.dataset.live = '1';
    document.getElementById('overlay').hidden = true;
  });
  await page.waitForTimeout(300);
}
const settle = page => page.waitForTimeout(350);

if (want('viewer')) for (const vp of SHAPES) {
  if (vp.tag === 'phone') continue;
  console.log(`viewer ${vp.tag} ${vp.w}x${vp.h}@${vp.dsf}`);
  const { ctx, page, sockets, link } = await viewer(vp);
  await shot(page, 'viewer-waiting', vp);
  await goLive(page); await shot(page, 'viewer-live', vp);
  await page.evaluate(() => document.getElementById('btn-settings').click()); await page.waitForTimeout(500);
  await shot(page, 'viewer-settings-general', vp);
  const measured = await page.evaluate(() => ({ docW: document.documentElement.scrollWidth, winW: innerWidth,
    label: getComputedStyle(document.querySelector('.settings-page .cell .main b')).fontSize, value: getComputedStyle(document.querySelector('.settings-page .select-row .value')).fontSize,
    cell: Math.round(document.querySelector('.settings-page .select-row').getBoundingClientRect().height) }));
  await page.click('[data-picker="night-mode"]'); await settle(page); await shot(page, 'viewer-picker-night', vp);
  // "Follow the browser" (dark here), so the rest of the pass stays in the night colours.
  await page.click('#picker-options .option:nth-child(2)'); await settle(page); await shot(page, 'viewer-settings-general-picked', vp);
  await page.click('[data-settings-page="display"]'); await settle(page); await shot(page, 'viewer-settings-display', vp);
  await page.click('[data-picker="ui-scale"]'); await settle(page); await shot(page, 'viewer-picker-ui', vp);
  await page.keyboard.press('Escape'); await settle(page);
  await page.click('#settings-display details > summary'); await page.waitForTimeout(700); await shot(page, 'viewer-settings-display-advanced', vp);
  await page.click('[data-picker="codec"]'); await settle(page); await shot(page, 'viewer-picker-codec', vp);
  await page.keyboard.press('Escape'); await settle(page);   // a menu has no Cancel (1.6.0): Esc or a tap outside
  await page.click('[data-settings-page="connection"]'); await settle(page); await shot(page, 'viewer-settings-connection', vp);
  await page.locator('#settings-connection details > summary').first().click(); await page.waitForTimeout(700); await shot(page, 'viewer-settings-connection-diagnostics', vp);
  // 「兼容性检测」 and its ‹: back to the panel as it was, the row in view (2026-11-14: it went back to CarPlay).
  await page.click('#browser-check-show'); await settle(page); await shot(page, 'viewer-browser-check', vp);
  await page.click('#browser-check-continue'); await page.waitForTimeout(500); await shot(page, 'viewer-browser-check-back', vp);
  const back = await page.evaluate(() => { const row = document.getElementById('browser-check-show').getBoundingClientRect();
    return { panel: document.getElementById('settings').open, check: getComputedStyle(document.getElementById('browser-check')).display,
      rowShown: row.top >= 0 && row.bottom <= innerHeight, focused: document.activeElement?.id }; });
  console.log('    browser check back:', JSON.stringify(back));
  if (!back.panel || back.check !== 'none' || !back.rowShown) throw new Error('browser check: ‹ did not lead back to the panel');
  await page.click('#btn-close'); await page.waitForTimeout(400);
  link.down = true; for (const ws of sockets) await ws.close({ code: 1006, reason: 'test' }).catch(() => {});
  await page.waitForTimeout(2500); await shot(page, 'viewer-reconnecting', vp);
  console.log('   ', JSON.stringify({ ...measured, state: await page.evaluate(() => document.getElementById('app').dataset.state) }));
  await ctx.close();
}
// Day (1.5.0): the waiting screen, the panel and its sheets in the light colours, at the two shapes the car shows.
// Picking 夜间 in the sheet turns the page dark at once.
if (want('viewer')) for (const vp of SHAPES.slice(0, 2)) {
  console.log(`viewer day ${vp.tag}`);
  const { ctx, page } = await viewer(vp, { night: 'day' });
  await shot(page, 'viewer-waiting-day', vp);
  await goLive(page);
  await page.evaluate(() => document.getElementById('btn-settings').click()); await page.waitForTimeout(500);
  await shot(page, 'viewer-settings-general-day', vp);
  const seen = await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, panel: getComputedStyle(document.getElementById('settings')).backgroundColor,
    cell: getComputedStyle(document.querySelector('#settings .group')).backgroundColor, label: getComputedStyle(document.querySelector('#settings .cell .main b')).color,
    waiting: getComputedStyle(document.getElementById('overlay')).backgroundColor, link: document.getElementById('box-link-panel').href, docW: document.documentElement.scrollWidth, winW: innerWidth }));
  console.log('   ', JSON.stringify(seen));
  await page.click('[data-picker="night-mode"]'); await settle(page); await shot(page, 'viewer-picker-night-day', vp);
  await page.keyboard.press('Escape'); await settle(page);
  await page.click('[data-settings-page="display"]'); await settle(page); await shot(page, 'viewer-settings-display-day', vp);
  await page.click('#settings-display details > summary'); await page.waitForTimeout(700); await shot(page, 'viewer-settings-display-advanced-day', vp);
  await page.click('[data-settings-page="connection"]'); await settle(page);
  await page.locator('#settings-connection details > summary').first().click(); await page.waitForTimeout(700); await shot(page, 'viewer-settings-connection-day', vp);
  await page.click('[data-settings-page="general"]'); await settle(page);
  // The location switch without the browser's permission (headless refuses it): a capsule floating at the panel's
  // foot (1.7.0; at the top, in the layout, from 1.6.2; an alert in 1.6.1, a line under the group before), gone by
  // itself; the switch goes back.
  await page.click('#car-location-on'); await page.waitForTimeout(900); await shot(page, 'viewer-settings-general-day-capsule', vp);
  await page.waitForTimeout(6500);
  await page.click('[data-picker="night-mode"]'); await settle(page);
  await page.click('#picker-options .option:nth-child(4)'); await settle(page); await shot(page, 'viewer-settings-general-day-to-night', vp);
  console.log('   ', JSON.stringify(await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, panel: getComputedStyle(document.getElementById('settings')).backgroundColor,
    link: document.getElementById('box-link-panel').href }))));
  await ctx.close();
}
if (want('viewer')) {   // English labels (the longest strings) at the windowed shape
  const vp = SHAPES[0];
  const { ctx, page } = await viewer(vp, { lang: 'en' });
  await shot(page, 'viewer-waiting-en', vp);
  await page.evaluate(() => document.getElementById('btn-settings').click()); await page.waitForTimeout(500); await shot(page, 'viewer-settings-general-en', vp);
  await page.click('[data-picker="night-mode"]'); await settle(page); await shot(page, 'viewer-picker-night-en', vp);
  await page.keyboard.press('Escape'); await settle(page);
  await page.click('[data-settings-page="display"]'); await settle(page); await shot(page, 'viewer-settings-display-en', vp);
  await page.click('#settings-display details > summary'); await page.waitForTimeout(700); await shot(page, 'viewer-settings-display-advanced-en', vp);
  await ctx.close();
}
// What the waiting screen says of the box and the iPhones (2026-12-27, waiting.ts), in both languages at the car's window
// and once by day and on a phone. Nothing under the title may move the rows: their place is measured against the first.
const WAITS = { ready: { phones: 2 }, calling: { phones: 2, step: 'calling', phone: '小王的 iPhone' }, joining: { phones: 2, step: 'joining', phone: '小王的 iPhone' },
  absent: { phones: 1, phone: '小王的 iPhone', why: 'absent' }, 'absent-all': { phones: 2, why: 'absent' }, refused: { phones: 1, phone: '小王的 iPhone', why: 'refused' },
  wifi: { phones: 1, step: 'calling', phone: '一部名字特别长的 iPhone 15 Pro Max', why: 'wifi' }, unpaired: { phones: 1, phone: '小王的 iPhone', why: 'unpaired' },
  ended: { phones: 1, ended: true }, update: { phones: 1, update: 'available' }, updating: { phones: 1, update: 'installing' },
  'no-phone': { phones: 0 }, 'no-identity': { phones: 0, lacks: 'identity' }, 'bad-identity': { lacks: 'identity-unusable' },
  'no-bluetooth': { phones: 1, lacks: 'bluetooth-failed' }, 'old-box': null };
if (want('waits')) for (const [vp, opts] of [[SHAPES[0], {}], [SHAPES[0], { lang: 'en', tag: '-en' }], [SHAPES[0], { night: 'day', tag: '-day', only: ['calling', 'absent', 'update'] }], [SHAPES[3], { only: ['wifi', 'no-identity'] }]]) {
  let rows = null;
  for (const [name, note] of Object.entries(WAITS)) {
    if (opts.only && !opts.only.includes(name)) continue;
    const { ctx, page } = await viewer(vp, { ...opts, note });
    await shot(page, `waits-${name}${opts.tag ?? ''}`, vp);
    const seen = await page.evaluate(() => { const box = document.getElementById('box-link').getBoundingClientRect(), hint = document.getElementById('connection-hint'), range = document.createRange();
      range.selectNodeContents(hint); const words = range.getBoundingClientRect();
      return { row: Math.round(box.top), lines: hint.textContent ? Math.round(words.height / parseFloat(getComputedStyle(hint).lineHeight)) : 0, call: !document.getElementById('btn-call').hidden,
        docW: document.documentElement.scrollWidth, winW: innerWidth, docH: document.getElementById('overlay').scrollHeight, winH: innerHeight }; });
    if (seen.call) rows ??= seen.row;
    if (seen.docW > seen.winW || seen.docH > seen.winH || seen.lines > (vp.tag === 'phone' ? 3 : 2) || (seen.call && vp.tag !== 'phone' && Math.abs(seen.row - rows) > 1)) { console.log('  WRONG', name, JSON.stringify(seen)); process.exitCode = 1; }
    await ctx.close();
  }
}
// The box page (1.5.0: the panel's twin). A name is a state of render_settings_states.py, with #net, #update or #more
// for a category other than the first. Each is opened as the CarPlay page's settings panel links to it, with
// ?night=1 or 0 and from=panel (the bar's button then reads 返回), in a browser whose own preference is the opposite: a
// picture in the wrong colours shows at once.
// 'ask-install' went with 1.5.4 (the update is confirmed in place); 'capsule' and 'notices' (1.6.0, 1.6.2) were never
// photographed until the 2026-11-29 review. A name render_settings_states.py does not write fails the run. en-…: the page
// in English (2026-12-27); what does not fit its line there is named.
const BOX = ['fresh', 'live', 'live#net', 'live#more', 'available#update', 'checking#update', 'invited#update', 'live-open', 'invited', 'hot',
  'bt-failed', 'pair-waiting', 'pair-looking', 'pair-nothing', 'pair-again', 'pair-confirm', 'ask-remove', 'ask-add', 'ask-update', 'capsule',
  'notices', 'notices#net', 'no-domain#net', 'identity', 'upgrading#update', 'diag', 'reset',
  'en-live-open', 'en-live#net', 'en-live#more', 'en-available#update', 'en-bt-failed', 'en-bt-failed#net', 'en-pair-looking', 'en-pair-again',
  'en-ask-add', 'en-capsule', 'en-notices#net', 'en-no-domain#net', 'en-diag', 'en-reset'];
if (want('box')) for (const vp of SHAPES) {
  console.log(`box ${vp.tag} ${vp.w}x${vp.h}@${vp.dsf}`);
  for (const name of BOX) {
    const [state, pane] = name.split('#');
    for (const night of (vp.tag === 'tesla-window' || vp.tag === 'phone' ? [1, 0] : [1])) {
      const ctx = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: vp.dsf, locale: 'zh-CN', colorScheme: night ? 'light' : 'dark' });
      const page = await ctx.newPage();
      page.on('pageerror', e => console.log('  pageerror:', e.message));
      const english = state.startsWith('en-');
      const reply = await page.goto(`${box.url}${english ? state : `box-${state}`}.html?night=${night}&from=panel&lang=${english ? 'en' : 'zh'}${pane ? `#${pane}` : ''}`);
      await page.waitForTimeout(300);
      if (!reply?.ok()) { console.log('  MISSING', name, 'is not a state of render_settings_states.py'); process.exitCode = 1; await ctx.close(); continue; }
      await shot(page, `box-${name.replace('#', '-')}-${night ? 'night' : 'day'}`, vp);
      const seen = await page.evaluate(() => {
        const px = sel => { const e = document.querySelector(sel); return e ? Math.round(parseFloat(getComputedStyle(e).fontSize) * 10) / 10 : null; };
        const rect = sel => { const e = document.querySelector(sel); if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; };
        return { h1: px('h1'), label: px('.pane.first .cell .main b'), cell: rect('.pane.first .cell'), nav: rect('.nav a'), theme: document.documentElement.dataset.theme, bg: getComputedStyle(document.body).backgroundColor,
          docW: document.documentElement.scrollWidth, winW: innerWidth, y: scrollY, query: location.search,
          cut: [...document.querySelectorAll('b, span, div, button, h1, a')].filter(e => e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0
            && getComputedStyle(e).textOverflow === 'ellipsis').map(e => e.textContent.trim().slice(0, 60)) };
      });
      if (seen.cut.length) console.log('  CUT', name, JSON.stringify(seen.cut));
      if (seen.docW > seen.winW || seen.theme !== (night ? 'dark' : 'light') || seen.query || (seen.y && state !== 'live-open')) console.log('  WRONG', name, JSON.stringify(seen));
      if (name === 'live' && night) console.log('   ', JSON.stringify(seen));
      await ctx.close();
    }
  }
}
// 「小」 and 「大」 (1.8.2): the panel and the box page grow and shrink with 「CarPlay 内容大小」, in the car's window.
if (want('sizes')) for (const vp of SHAPES.filter(v => v.tag === 'tesla-window')) for (const size of [85, 115]) {
  const { ctx, page } = await viewer(vp, { uiScale: size });
  await page.evaluate(() => document.getElementById('btn-settings').click()); await page.waitForTimeout(500);
  await page.click('[data-settings-page="display"]'); await settle(page); await shot(page, `viewer-settings-display-size${size}`, vp);
  const panel = await page.evaluate(() => { const cell = document.querySelector('.settings-page:not([hidden]) .group .cell');
    return { rem: getComputedStyle(document.documentElement).fontSize, label: getComputedStyle(cell).fontSize, row: Math.round(cell.getBoundingClientRect().height) }; });
  await ctx.close();
  const ctx2 = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: vp.dsf, locale: 'zh-CN', colorScheme: 'dark' });
  const page2 = await ctx2.newPage(); page2.on('pageerror', e => console.log('  pageerror:', e.message));
  await page2.goto(`${box.url}box-live.html?night=1&from=panel&size=${size}`); await page2.waitForTimeout(300);
  await shot(page2, `box-live-size${size}-night`, vp);
  const boxPage = await page2.evaluate(() => ({ rem: getComputedStyle(document.documentElement).fontSize,
    label: getComputedStyle(document.querySelector('.pane.first .cell .main b')).fontSize, row: Math.round(document.querySelector('.pane.first .cell').getBoundingClientRect().height) }));
  await ctx2.close();
  console.log(`size ${size} ${vp.tag}: panel ${JSON.stringify(panel)} box page ${JSON.stringify(boxPage)}`);
}
// Twins (1.5.1): the panel's title bar, categories and first heading sit where the box page's do. The two style sheets
// live apart, so this is measured, shape by shape - the car's windows, a phone, a narrow window and one wider than the
// 1440 px the columns keep to. More than half a pixel apart is said and fails the run. (Playwright hides scrollbars. A
// browser with standing ones puts the box page's at the window's edge, beside the bar, and the panel's beside its page.)
const PLACES = selectors => Object.fromEntries(Object.entries(selectors).map(([name, selector]) => {
  const r = document.querySelector(selector).getBoundingClientRect();
  return [name, { x: r.left, y: r.top, r: innerWidth - r.right, w: r.width, h: r.height, c: r.left + r.width / 2 }];
}));
// The titles are compared by their centre (c): since 1.6.1 they are different words (「AutoPlay」 / 「AutoPlay 设置」),
// both centred in the bar, so their left edges differ by half the difference in width.
const COMPARED = { bar: 'yh', title: 'cyh', button: 'xywh', category: 'xyh', heading: 'xy', group: 'xyr', row: 'xrh' };
// Two pairs (1.6.0): a page whose first group has a title (通用 / 网络) and one whose first group has none (连接 / 高级:
// their group titles only repeated the category's name).
const TWIN_PAGES = [{ panel: 'general', box: 'net', titled: true }, { panel: 'connection', box: 'more', titled: false }];
// 1.8.2: at 「小」 and 「大」 too, in the car's windows: the panel takes the size from the box, the box page from the link.
const TWIN_RUNS = [...[...SHAPES, { w: 600, h: 800, dsf: 2, tag: 'narrow' }, { w: 1710, h: 960, dsf: 1, tag: 'wide' }].map(vp => ({ vp, size: 100 })),
  ...SHAPES.filter(vp => vp.tag.startsWith('tesla')).flatMap(vp => [85, 115].map(size => ({ vp, size })))];
if (want('twins')) for (const { vp, size } of TWIN_RUNS) for (const pair of TWIN_PAGES) {
  const { ctx, page } = await viewer(vp, { uiScale: size });
  await page.evaluate(() => document.getElementById('btn-settings').click()); await page.waitForTimeout(500);
  await page.click(`[data-settings-page="${pair.panel}"]`); await settle(page);
  const shown = '.settings-page:not([hidden])';
  const panel = await page.evaluate(PLACES, { bar: 'dialog[open] header', title: 'dialog[open] header h2', button: '#btn-close', category: '.settings-nav button',
    ...(pair.titled ? { heading: `${shown} .group-title` } : {}), group: `${shown} .group`, row: `${shown} .group .cell` });
  await ctx.close();
  const ctx2 = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: vp.dsf, locale: 'zh-CN', colorScheme: 'dark' });
  const page2 = await ctx2.newPage();
  await page2.goto(`${box.url}box-live.html?night=1&from=panel&size=${size}#${pair.box}`); await page2.waitForTimeout(300);
  const twin = await page2.evaluate(PLACES, { bar: 'header', title: 'header h1', button: 'a.done', category: '.nav a',
    ...(pair.titled ? { heading: '.pane:target .group-title' } : {}), group: '.pane:target .group', row: '.pane:target .group .cell' });
  await ctx2.close();
  const apart = Object.entries(COMPARED).filter(([name]) => panel[name]).flatMap(([name, keys]) => [...keys].filter(k => Math.abs(panel[name][k] - twin[name][k]) > 0.5)
    .map(k => `${name}.${k} ${Math.round(panel[name][k] * 10) / 10} / ${Math.round(twin[name][k] * 10) / 10}`));
  console.log(`twins ${vp.tag}${size === 100 ? '' : ` size ${size}`} ${vp.w}x${vp.h} ${pair.panel}/${pair.box}: ${apart.length ? 'APART (panel / box page) ' + apart.join('; ') : `same (bar ${Math.round(panel.bar.h)} px, title centred at ${Math.round(panel.title.c)}, button at ${Math.round(panel.button.x)}, first group at ${Math.round(panel.group.y)})`}`);
  if (apart.length) process.exitCode = 1;
}
await browser.close(); dist.server.close(); box.server.close();
