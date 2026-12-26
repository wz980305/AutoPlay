// The box page in a browser (2026-12-27): what no test in Python sees. The real SettingsPage runs here, on 127.0.0.1, with
// a box made up in this file: no box, iPhone or car is needed.
//
//   node scripts/check-box.mjs            # needs python3, playwright-core and a Chromium (CHROME=<path>)
//
// Checked: an open page follows what happens (settings_ui.FOLLOW), but not under a finger; a pressed button says it was
// pressed and sends once (PRESS); the language travels from the CarPlay page's link and stays (settings_en); each of these
// without leaving anything of it in the address.
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ONECLOUD = fileURLToPath(new URL('../../../box/scripts/onecloud', import.meta.url));
// The box: its state is one line of JSON at a time on standard input; what it was asked for comes back on standard output.
const BOX = `
import json, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(ONECLOUD)})
from settings_page import SettingsPage
from status_model import Status
tmp = tempfile.TemporaryDirectory(); root = Path(tmp.name); (root / "state").mkdir()
status = Status(ssid="AutoPlay", home="http://127.0.0.1/", own_name="car.example.com", entries=["https://car.example.com/"], identity=True)
status.set("bluetooth", "starting", "powering"); status.set("identity", "provided")
heat = [58]; in_use = [None]; slow = [0]
page = SettingsPage(root / "state", status.snapshot, lambda reason: None, lambda: [], root=root, thermal=lambda: ({"soc": heat[0]}, {}))
PHONES = {"02:00:00:00:00:01": "iPhone A", "02:00:00:00:00:02": "iPhone B"}
page.pairing.devices = lambda: PHONES
page.pairing.presence = lambda: {"active": in_use[0], "last_phone": "02:00:00:00:00:01"} if in_use[0] else {"last_phone": "02:00:00:00:00:01"}
page.pairing.joining = lambda: None
def end(seconds=None):
    print("end", flush=True); time.sleep(slow[0]); in_use[0] = None
page.pairing.end_carplay = end
page.check_stale = lambda found: False
page.start(0)
print("port", page.server.server_address[1], flush=True)
for line in sys.stdin:
    said = json.loads(line)
    if "bluetooth" in said: status.set("bluetooth", *said["bluetooth"])
    if "heat" in said: heat[0] = said["heat"]
    if "in_use" in said: in_use[0] = said["in_use"]
    if "slow" in said: slow[0] = said["slow"]
    print("ok", flush=True)
page.stop()
`;
const box = spawn('python3', ['-c', BOX], { stdio: ['pipe', 'pipe', 'inherit'] });
const heard = []; let more = () => {};
box.stdout.on('data', d => { heard.push(...String(d).split('\n').filter(Boolean)); more(); });
const until = (test, ms = 10_000) => new Promise((ok, no) => {
  const end = setTimeout(() => no(new Error('the box said nothing')), ms);
  const look = () => { const found = heard.find(test); if (found) { clearTimeout(end); more = () => {}; ok(found); } };
  more = look; look();
});
const tell = async state => { heard.splice(0, heard.length, ...heard.filter(l => l !== 'ok')); box.stdin.write(JSON.stringify(state) + '\n'); await until(l => l === 'ok'); };

let chromium;
try { ({ chromium } = await import('playwright-core')); }
catch { ({ chromium } = await import('playwright')); }
const failed = [];
const check = (name, ok, seen = '') => { console.log(`${ok ? '  ok  ' : '  FAIL'} ${name}${seen ? ` (${seen})` : ''}`); if (!ok) failed.push(name); };
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox'] });
try {
  const port = Number((await until(l => l.startsWith('port '))).split(' ')[1]), url = `http://127.0.0.1:${port}/`;
  const ctx = await browser.newContext({ viewport: { width: 773, height: 601 }, locale: 'zh-CN' });
  const page = await ctx.newPage(); const errors = []; page.on('pageerror', e => errors.push(e.message));
  let loads = 0; page.on('load', () => loads++);
  const text = selector => page.locator(selector).allInnerTexts();
  const within = async (ms, test) => { const start = Date.now(); while (Date.now() - start < ms) { if (await test().catch(() => false)) return Date.now() - start; await page.waitForTimeout(100); } return null; };

  // It follows what happens
  await page.goto(url);
  check('opened while the box starts, it says so', (await text('.node .state')).includes('正在启动'));
  await tell({ bluetooth: ['on'] });
  let ms = await within(9000, async () => (await text('.node .state')).includes('运行中'));
  check('and that it runs, by itself', ms !== null, ms === null ? '' : `after ${(ms / 1000).toFixed(1)} s`);
  await tell({ in_use: '02:00:00:00:00:01' });
  ms = await within(9000, async () => (await text('summary .value')).includes('正在使用'));
  check('an iPhone that has connected is in use on the open page', ms !== null, ms === null ? '' : `after ${(ms / 1000).toFixed(1)} s`);
  let before = loads; await tell({ heat: 61 }); await page.waitForTimeout(6500);
  check('another temperature is no reason to load it again', loads === before, `${loads - before} loads`);

  // Not under a finger
  await page.locator('summary').nth(1).click(); before = loads;
  await tell({ bluetooth: ['failed', 'hci-busy'] }); await page.waitForTimeout(6500);
  check('a row unfolded stays unfolded', loads === before && await page.locator('details[open]').count() === 1);
  await page.locator('summary').nth(1).click();
  ms = await within(9000, async () => (await text('.banner b')).length > 0);
  check('folded again, the page catches up', ms !== null);
  await tell({ bluetooth: ['on'] }); await within(9000, async () => (await text('.banner b')).length === 0);

  // A button that takes its time
  await tell({ slow: 2 }); heard.length = 0;
  await page.locator('summary').first().click();
  const button = page.locator('details[open] button', { hasText: '断开 CarPlay' });
  // Watched from inside: from out here a page that is being left does not answer until the next one is there.
  await button.evaluate(b => { new MutationObserver(() => { if (b.classList.contains('busy')) sessionStorage.setItem('seen-busy', '1'); })
    .observe(b, { attributes: true }); setTimeout(() => b.click(), 800); });
  await button.click({ noWaitAfter: true });
  ms = await within(9000, async () => !(await text('summary .value')).includes('正在使用'));
  check('a pressed button shows that it works', await page.evaluate(() => sessionStorage.getItem('seen-busy')) === '1');
  check('CarPlay has ended', ms !== null);
  check('and was asked for once, pressed twice', heard.filter(l => l === 'end').length === 1, `${heard.filter(l => l === 'end').length} times`);
  check('nothing is busy any more', await page.locator('button.busy').count() === 0);

  // The language of the CarPlay page
  await page.goto(`${url}?night=0&from=panel&size=100&lang=en#update`);
  check('English, as the CarPlay page', await page.locator('h1').innerText() === 'AutoPlay settings' && await page.locator('html').getAttribute('lang') === 'en');
  check('with a clean address', await page.evaluate(() => location.search) === '' && await page.evaluate(() => location.hash) === '#update');
  await page.goto(url);
  check('kept for the next visit', await page.locator('h1').innerText() === 'AutoPlay settings');
  before = loads; await page.waitForTimeout(6500);
  check('and an open page in English does not load itself again and again', loads === before, `${loads - before} loads`);
  await page.goto(`${url}?night=0&from=panel&lang=zh`);
  check('and Chinese again', await page.locator('h1').innerText() === 'AutoPlay 设置');
  // A file is nothing for a car: there the row leads to a code for the iPhone; anywhere else to the file.
  await page.goto(`${url}?night=1&from=panel&lang=zh#more`);
  await page.locator('a', { hasText: '下载诊断记录' }).click();
  check('the diagnostics in the car: a code to scan', await page.locator('svg.qr').count() === 1 && new URL(page.url()).pathname === '/diag');
  await page.locator('a.done').click();
  check('and back to where it was', new URL(page.url()).hash === '#more' && await page.locator('#more').isVisible());
  const abroad = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'en-GB' }); const phone = await abroad.newPage();
  await phone.goto(url);
  check('its diagnostics are the file', await phone.locator('a[data-car]').getAttribute('href') === '/diag.txt');
  check('a phone in English that opened it itself', await phone.locator('h1').innerText() === 'AutoPlay settings');
  check('no errors in the page', !errors.length, errors.join('; ').slice(0, 200));
} finally { await browser.close(); box.stdin.end(); box.kill(); }
console.log(failed.length ? `box page: ${failed.length} failed` : 'box page: all as it should be');
process.exit(failed.length ? 1 : 0);
