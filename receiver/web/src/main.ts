import { capsule } from './capsule';
import { startup, startupStats } from './startup';
import { InputController } from './input';
import { VideoPlayer } from './video';
import { Connection, PAGE_ID } from './ws';
import { LagProbe } from './lag';
import { windowResolution, exactResolution, showsExact, areaSize, sameStream, frameRateCheck, contentScale, type Area } from './display-fit';
import { TESLA } from './flags';
import { keepPage } from './keep';
import { screenFor, type BoxNote, type Screen } from './waiting';
import { askAccess } from './access';
import { t, language, setLanguage, type Key } from './i18n';
import { boxPageUrl, isNight, nextTurn, panelFromHash, parseNightMode, type BoxLinkFrom } from './night';
import { roughPlace, sunTimes, zonePlace, type Place, type SunTimes } from './sun';
import { PageWatch, pageMark } from './fresh';
import { hudLines } from './debug-hud';
import { compatDisplayOn } from './compat-display';
import { askBox, READ_MS, WRITE_MS } from './ask-box';
import { LocationFeed, askLocation, autoDatum, browserZone, compassText, gcjToWgs, inChina, type Fix } from './location';
import { attachPickers, refreshPickers } from './picker';
import type { ServerMessage, ClientMessage } from './protocol';

function el<T extends HTMLElement = HTMLElement>(id: string): T { return document.getElementById(id) as T; }
const canvas = el<HTMLCanvasElement>('screen');
const surface = el('surface');
const screen = el('screen-container');
const panel = el<HTMLDialogElement>('settings');
const overlay = el('overlay'), app = el('app');
const url = new URL(location.href);
const fromUrl = url.searchParams.get('token');
if (fromUrl) { localStorage.setItem('playport-token', fromUrl); url.searchParams.delete('token'); history.replaceState(null, '', url); }
const token = fromUrl || (window as unknown as { playportToken?: string }).playportToken || localStorage.getItem('playport-token') || '';
let active = false, painted = false, frames = 0, lastStats = performance.now();
// Reported to the box every 10 s for its persistent drive diagnostics (no personal data).
let reportFrames = 0, reportBytes = 0, reportStart = performance.now();
// Touch-to-picture: from a finger down on a still picture to the next painted frame (network both ways,
// the iPhone's render and encode, our decode). An animating screen would answer with a frame it was
// sending anyway, so only taps after at least 150 ms without a frame count.
let lastPaintAt = 0, handledDownAt = 0, touchSum = 0, touchCount = 0, touchMax = 0, reports = 0;
// The same, per second, for the debug overlay (debug-hud.ts).
let hudFrames = 0, hudBytes = 0, hudStart = performance.now();
/** The page's state (viewer audit V3). The screen without a picture is a function of it, of how long the link to the box
 *  has been down and of what the box last said about itself and the iPhones (waiting.ts, 2026-12-27). */
let state: Key = token ? 'connecting' : 'access';
/** When the link to the box went down (or the page started without one, or the car woke it up without one). */
let linkDownAt = performance.now();
let note: BoxNote | null = null;
/** The box's goodbye, and when: what the link went down for. */
let farewell: { why: 'update' | 'restart'; at: number } | null = null;
function screenNow(): Screen {
  const now = performance.now();
  return screenFor(state, (now - linkDownAt) / 1000, note, farewell && { why: farewell.why, seconds: (now - farewell.at) / 1000 });
}
function hintText(view: Screen): string {
  if (!view.hint) return '';
  const text = t(view.hint as Key, view.name ?? 'iPhone');
  return view.seconds === null ? text : `${text}${language === 'zh' ? '' : ' '}${t('waited')}${view.seconds / 60}${t('minutesUnit')}`;
}
let lastAutoTarget = '', autoTimer = 0, leftTimer = 0, displayBusy = false;
/** A change that cannot wait for the next session (codec failed, a setting changed by hand): why, for the box's log. */
let urgentChange = '';
/** This page asked for a renegotiation: keep the layout of the picture on screen until the new one comes. */
let expectRestart = false, expectTimer = 0;
interface Display { width: number; height: number; fps: number; uiScale: number; hevc: boolean; areas?: Area[]; area?: number; pending?: boolean;
  /** The window's real width the box holds, and the width CarPlay is told, in mm (2026-12-15; absent from an older box). */
  realWidthMm?: number; widthMm?: number;
  /** The car-location switch and the datum of the browser's coordinates (1.4.0; absent from an older box). */
  carLocation?: boolean; carLocationDatum?: string; }
let display: Display | null = null;
/** 「增强模式」 (2026-10-23 to 1.8.0) rendered CarPlay larger and shrank it into the window. It went on 2026-12-15
 *  (ADR-26): in a Tesla the window's own pixels are the sharpest (a picture shrunk into the window is resampled), and
 *  CarPlay's size is the 「CarPlay 内容大小」 setting's. The flag a browser may still hold is dropped. */
try { localStorage.removeItem('f50-performance-mode'); } catch { /* Nothing to drop. */ }
/** The long side is capped at 1920 (1.3.2). The "Allow 2560" switch of 1.0-1.3.1 is gone: it only raised the cap for a
 *  2.5K screen, a Tesla's widest page (borderless, 1256 CSS px at 1.53, a mode gone since 1.6.6) was 1922 px and came out 2 px wider with it, and
 *  an MCU2 (Atom) Tesla must never be sent 2560 (hardware review H1). The flag a browser may still hold is dropped. */
try { localStorage.removeItem('f50-allow-2560'); } catch { /* Nothing to drop. */ }
/** The window's size in device pixels as the browser lays it out (2026-12-15; null until measured or where the browser
 *  cannot say): the stream is made this size, so each of its pixels is one of the screen's (exactResolution). */
let deviceBox: Area | null = null;
/** Whether the picture is laid out one stream pixel per device pixel now (fit): for the box's log and the debug overlay. */
let shownExact = false;
/** The window's width on the screen in mm (2026-12-15). A Tesla's CSS pixel is 1/96 inch: 1.53 device pixels at
 *  147 ppi (Model 3 Highland, Model Y); a 2022 Model 3's 15-inch screen at 151 ppi is 2.7 % smaller. CarPlay is told
 *  this width (DisplayState.physicalWidthMm on the box), so it draws at its own size in any window. */
const windowMm = () => Math.round(screen.clientWidth * 25.4 / 96);
const nightSelect = el<HTMLSelectElement>('night-mode');
nightSelect.value = parseNightMode(localStorage.getItem('f50-night-mode'));
const darkQuery = matchMedia('(prefers-color-scheme: dark)');
let sentNight: boolean | null = null;
/** Where 「日落到日出」 reckons the sun from (1.6.5): the car's position when this browser has given one (the car
 *  location feed, or one position asked for when the owner picks 「日落到日出」), kept rounded to 0.1°; otherwise the
 *  main city of the browser's time zone (sun.ts); otherwise 18:30-06:30. Today's two times are kept too, for
 *  index.html's head, which decides day or night before this bundle runs. */
const SUN_PLACE = 'f50-sun-place', SUN_TIMES = 'f50-sun-times';
function storedPlace(): (Place & { at?: number }) | null {
  try {
    const kept = JSON.parse(localStorage.getItem(SUN_PLACE) ?? 'null') as (Place & { at?: number }) | null;
    return kept && Number.isFinite(kept.lat) && Number.isFinite(kept.lon) && Math.abs(kept.lat) <= 90 && Math.abs(kept.lon) <= 180 ? kept : null;
  } catch { return null; }
}
const kept = storedPlace();
let carPlace: Place | null = kept ? { lat: kept.lat, lon: kept.lon } : null;
/** When the kept place was last confirmed; a day on, start-up asks again where the browser allows it (a long trip). */
let placeAt = kept?.at ?? 0;
const zoneSun = zonePlace(browserZone());
const sunPlace = (): Place | null => carPlace ?? zoneSun;
const sunOn = (day: Date): SunTimes | null => { const place = sunPlace(); return place ? sunTimes(day, place) : null; };
let keptSun = '';
function sunToday(): SunTimes | null {
  const sun = sunOn(new Date());
  const text = sun ? `${sun.rise},${sun.set}` : '';
  if (text !== keptSun) { keptSun = text; try { if (sun) localStorage.setItem(SUN_TIMES, text); else localStorage.removeItem(SUN_TIMES); } catch { /* the head falls back to 18:30-06:30 */ } }
  return sun;
}
/** For the box's log (numbers only): where today's sun comes from (2 the car, 1 the time zone, 0 none: 18:30-06:30)
 *  and the two times in minutes, while 「日落到日出」 is chosen. */
function sunStats(): Record<string, number> {
  if (parseNightMode(nightSelect.value) !== 'schedule') return {};
  const sun = sunToday();
  return { sunFrom: carPlace ? 2 : zoneSun ? 1 : 0, ...(sun ? { sunRise: sun.rise, sunSet: sun.set } : {}) };
}
/** A position from this browser (WGS-84 as the browser gives it): kept when it moves the rounded place. */
function rememberPlace(lat: number, lon: number) {
  const place = roughPlace(lat, lon), same = carPlace?.lat === place.lat && carPlace?.lon === place.lon;
  if (same && Date.now() - placeAt < 3_600_000) return;   // a fix a second from the location feed: write rarely
  carPlace = place; placeAt = Date.now();
  try { localStorage.setItem(SUN_PLACE, JSON.stringify({ ...place, at: placeAt })); } catch { /* used for this visit only */ }
  if (!same) { syncNight(); applyTheme(); }
}
/** One position for the sun, at low accuracy (a day old will do). prompt: the owner just picked 「日落到日出」, so the
 *  browser may ask; otherwise only where it has been allowed already (no prompt at start-up). */
function placeForSun(prompt: boolean) {
  const geo = navigator.geolocation;
  if (!geo || (carPlace && Date.now() - placeAt < 86_400_000)) return;
  const ask = () => { try { geo.getCurrentPosition(p => rememberPlace(p.coords.latitude, p.coords.longitude), () => { /* the zone's city stands in */ }, { enableHighAccuracy: false, maximumAge: 86_400_000, timeout: 20_000 }); } catch { /* none */ } };
  if (prompt) { ask(); return; }
  const permissions = (navigator as Navigator & { permissions?: Permissions }).permissions;
  permissions?.query({ name: 'geolocation' as PermissionName }).then(state => { if (state.state === 'granted') ask(); }, () => {});
}

/** Box page (pairing, network, update), when the device startup announced one: same host, plain HTTP. The link
 *  carries the day/night this page asks CarPlay for, read again at the tap (a schedule may have turned since the page
 *  was drawn), so the box page shows the colours CarPlay does, and where it was tapped - the waiting screen or the
 *  settings panel - so the box page's 返回 leads back there (1.5.0). */
const boxPort = Number((window as unknown as { playportBoxSettingsPort?: number }).playportBoxSettingsPort) || 0;
const nightNow = () => isNight(parseNightMode(nightSelect.value), new Date(), darkQuery.matches, sunToday());
const boxLinks: [HTMLAnchorElement, BoxLinkFrom][] = boxPort ? [[el<HTMLAnchorElement>('box-link'), 'page'], [el<HTMLAnchorElement>('box-link-panel'), 'panel']] : [];
const aimBoxLinks = () => {
  const turn = nextTurn(parseNightMode(nightSelect.value), new Date(), sunOn);
  for (const [link, from] of boxLinks) link.href = boxPageUrl(location.hostname, boxPort, nightNow(), from, turn, display?.uiScale ?? null, language);
};
for (const [link] of boxLinks) { link.addEventListener('click', aimBoxLinks); link.hidden = false; }
/** Day or night for this page's own screens (1.5.0) - the waiting screen, the settings panel and its option sheets:
 *  the colours CarPlay is asked for, the same answer the links to the box page carry (re-aimed here too, so the two
 *  never differ). index.html's head sets it once before the first paint, by the same rule; from here on this does.
 *  The picture's surround and everything over the picture stay dark (style.css). */
function applyTheme() { document.documentElement.dataset.theme = nightNow() ? 'dark' : 'light'; aimBoxLinks(); }
applyTheme();
/** The panel grows and shrinks with 「CarPlay 内容大小」 (1.8.2): the root size times contentScale (style.css; a phone
 *  keeps its 17 px), applied with the box's own value once it is known and kept in this browser, so the next visit
 *  starts at it (index.html's head) instead of moving under the first look. The box page takes it from the link. */
function applyContentScale() {
  if (!display) return;
  const scale = String(contentScale(display.uiScale)), root = document.documentElement;
  if (root.style.getPropertyValue('--content-scale') === scale) return;
  root.style.setProperty('--content-scale', scale); saveFlag('f50-content-scale', scale);
}
function render() {
  applyContentScale();
  applyTheme();
  setLanguage(language);
  el<HTMLSelectElement>('language').value = language;
  refreshPickers();
  el('app').dataset.state = state;
  showScreen();
  el('btn-reload').hidden = state !== 'access';
  el('overlay').hidden = painted || holding;
  el('app').dataset.live = String(painted || holding);
  el('capabilities').textContent = !isSecureContext ? t('decodingInsecure') : typeof VideoDecoder === 'undefined' ? t('decodingMissing') : t('decodingOk');
  syncApply();
}
/** The screen without a picture: the title, the line under it and the rows, as waiting.ts has them. Written only where
 *  something changed: it is asked for every second while there is no link. */
let shownScreen = '';
function showScreen() {
  const view = screenNow(), hint = hintText(view), all = JSON.stringify([view, hint, language, note?.update]);
  if (all === shownScreen) return;
  shownScreen = all;
  el('connection-text').textContent = t(view.title as Key);
  el('connection-hint').textContent = hint;
  document.querySelector<HTMLElement>('.status .spinner')!.hidden = !view.busy;
  // 「连接 iPhone」 calls the added iPhones (invite). It is there, dimmed, before the box has said anything: a row that
  // came with the connection moved the ones under it.
  const call = el<HTMLButtonElement>('btn-call');
  call.hidden = view.call === null; call.disabled = view.call !== 'ready';
  // The box's own page is no help while the box itself does not answer: its row stays, dimmed (1.7.0). Taken away and
  // given back with the connection - at every load of this page too - it moved the row under it by half a row. Without
  // an iPhone, or with one that has forgotten the box, the row says what it leads to (2026-12-27).
  if (boxPort) {
    const row = el('box-link'), name = row.querySelector<HTMLElement>('b')!;
    if (view.boxReady) { row.removeAttribute('aria-disabled'); row.removeAttribute('tabindex'); } else { row.setAttribute('aria-disabled', 'true'); row.tabIndex = -1; }
    name.dataset.i18n = view.box; name.textContent = t(view.box as Key);
  }
  // A new version was announced on the box's own page alone, which nobody opens day by day (2026-12-27).
  for (const id of ['box-link', 'box-link-panel']) el(id).querySelector<HTMLElement>('.badge')!.hidden = note?.update !== 'available';
}
function fit() {
  // While CarPlay renegotiates, the last picture stays laid out as it was (the new areas belong to the next stream).
  if (expectRestart || (holding && holdForDisplay)) return;
  // With view areas the stream is larger than the area in use: the area fills the view from the top left and the
  // rest of the picture lies outside it (areaSize, display-fit.ts).
  // The area's share of the stream as declared: a stream decoded at another size than declared (a canvas scaled for
  // the old UI size, 2026-10-22) cut the area's right and bottom off when measured against the decoded size.
  const areas = display?.areas ?? [], area = areas.length > 1 ? areas[display?.area ?? 0] : undefined;
  // A stream of the window's own device pixels is shown at its own size from the top left (2026-12-15): stretched
  // over the window it was resampled in every column, softening each line of text. The one extra column or row of
  // the rounding to even lies outside the window (#screen-container.exact).
  const exact = !area && deviceBox !== null && showsExact({ width: canvas.width, height: canvas.height }, deviceBox);
  const dpr = window.devicePixelRatio || 1;
  const size = area && display ? areaSize(display.width, display.height, area, screen.clientWidth, screen.clientHeight)
    : exact ? { width: canvas.width / dpr, height: canvas.height / dpr }
    : areaSize(canvas.width, canvas.height, undefined, screen.clientWidth, screen.clientHeight);
  surface.style.width = `${size.width}px`; surface.style.height = `${size.height}px`;
  screen.classList.toggle('area', !!area);
  screen.classList.toggle('exact', exact);
  shownExact = exact;
}
/** Every notice on this page is a capsule (capsule.ts, 1.6.2). The decoder's own words go to the box's log (viewer
 *  stats ev 17), not on the screen. */
const notices = capsule(el('toast'));
const { stay, unstay, toast } = notices;
/** What the decoder reports, said for this page; its own words go to the box's log. Viewer log: ev 17 decoder
 *  (1 H.265 failed, auto went back to H.264; 2 H.265 failed, picked by hand; 3 no VideoDecoder; 4 not a secure page;
 *  5 a frame failed to decode). */
function decoderError(message: string) {
  if (!message) return;
  if (message.includes('H.265/HEVC')) {
    // This browser said it decodes H.265 but cannot: auto goes back to H.264 for good (on this browser); a codec
    // picked by hand stays as picked, and the capsule stays until it is changed, a tap on it going there.
    saveFlag('f50-hevc-failed', '1'); lastAutoTarget = ''; urgentChange = 'codec'; scheduleAuto();
    if (el<HTMLSelectElement>('codec').value === 'h265') {
      lifeEvent(17, { decoder: 2 }); stay(t('hevcManual'), () => openSetting('display', 'codec'));
    } else { lifeEvent(17, { decoder: 1 }); toast(t('hevcAuto')); }
    return;
  }
  if (message.startsWith('VideoDecoder is not available')) {
    lifeEvent(17, { decoder: isSecureContext ? 3 : 4 });
    stay(t(isSecureContext ? 'unsupported' : 'insecure'));
    return;
  }
  lifeEvent(17, { decoder: 5 }); toast(t('decodeFail'));
}
/** Auto quality (2026-10-14; a Tesla decodes a frame in ~1 ms, the XPeng in 60-100 ms): once this browser has
 *  shown it decodes fast (f50-fast-decoder, from the 10 s reports), auto picks the resolution from the screen's real
 *  pixels (CSS size x device pixel ratio, long side 1280-2560) and H.265 when the browser decodes it; a slow decoder
 *  keeps the CSS-size choice and H.264. The codec list (auto / H.264 / H.265) overrides. */
function readFlag(key: string) { try { return localStorage.getItem(key) ?? ''; } catch { return ''; } }
function saveFlag(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* Then auto stays as it was. */ } }
let hevcDecodes = false;
if (typeof VideoDecoder !== 'undefined') void VideoDecoder.isConfigSupported({codec:'hvc1.1.6.L120.B0',codedWidth:1920,codedHeight:1080})
  .then(support => { hevcDecodes = support.supported === true; scheduleAuto(); }).catch(() => {});
const fastDecoder = () => readFlag('f50-fast-decoder') === '1';
function wantHevc() {
  const codec = el<HTMLSelectElement>('codec').value;
  return codec === 'h265' || (codec === 'auto' && fastDecoder() && hevcDecodes && readFlag('f50-hevc-failed') !== '1');
}
let fastReports = 0, slowReports = 0;
/** Called with each 10 s report: three fast ones in a row mark this browser fast, three slow ones unmark it. */
function judgeDecoder(decodeMs: number, fps: number) {
  if (!(decodeMs > 0) || fps < 5) return;
  fastReports = decodeMs < 12 ? fastReports + 1 : 0;
  slowReports = decodeMs > 40 ? slowReports + 1 : 0;
  if (fastReports >= 3 && !fastDecoder()) { saveFlag('f50-fast-decoder', '1'); lastAutoTarget = ''; scheduleAuto(); }
  if (slowReports >= 3 && fastDecoder()) { saveFlag('f50-fast-decoder', '0'); lastAutoTarget = ''; scheduleAuto(); }
}
/** Automatic display only, once per browser: 60 fps chosen again by hand afterwards stays. */
let behindRun = 0;
function judgeFrameRate(caughtUp: number) {
  const check = frameRateCheck(behindRun, caughtUp, display?.fps ?? 0); behindRun = check.run;
  if (!check.lower || !display || displayBusy || readFlag('f50-fps-lowered') === '1') return;
  saveFlag('f50-fps-lowered', '1'); toast(t('fpsLowered'));
  void saveDisplay({ ...display, fps: 30 }, { reason: 'decoder' });
}
function send(message: ClientMessage) { if (active) connection.send(message); }
// Compatible display (compat-display.ts): automatic by the browser's version, or the switch in Display; chosen once
// per page, since a canvas keeps the kind it was made with (the switch reloads the page).
const compatDisplay = compatDisplayOn(readFlag('f50-compat-display'), navigator.userAgent);
const video = new VideoPlayer(canvas, decoderError, () => {
  if (!active) return;
  if (!shownOnce) { startup.mark('firstFrameMs'); connection.send({type:'stats', stats:{ev:16,...startupStats()}}); }
  frames++; reportFrames++; hudFrames++; if (!painted) unstay(); painted = true; shownOnce = true;
  // Only when it changes: writing `hidden` again, even with the value it has, makes the browser work out styles anew,
  // and this runs for every frame (measured 2026-12-25 with scripts/soak.mjs: one recalculation a frame, and 0.64 ms
  // of the main thread for a frame against 0.33 without it).
  if (!overlay.hidden) { overlay.hidden = true; firstLook(); }
  if (app.dataset.live !== 'true') app.dataset.live = 'true';
  if (holding) { holding = false; hideRecovering(); fit(); }
  if (wokeAt) { lifeEvent(14, { pictureMs: Math.round(performance.now() - wokeAt) }); wokeAt = 0; }
  const now = performance.now();
  if (input.lastDownAt > handledDownAt) {
    handledDownAt = input.lastDownAt;
    if (input.lastDownAt - lastPaintAt >= 150) { const took = now - input.lastDownAt; touchSum += took; touchCount++; touchMax = Math.max(touchMax, took); }
  }
  lastPaintAt = now;
}, () => send({ type:'keyframe' }), fit, compatDisplay);
// This page is silent (1.3.0, docs/AUDIO.md): the receiver offers the iPhone no audio at all, so music, navigation
// prompts, calls and Siri all play on the Tesla's Bluetooth. Audio frames a receiver built before 1.3.0 might still
// relay (wire types 3/4/6) are parsed by protocol.ts and dropped here.
const lag = new LagProbe();
const connection = new Connection(token, {
  onTiming(stats) { connection.send({type:'stats', stats:{ev:16,...stats}}); },
  onWire(message) {
    switch (message.kind) {
      case 'video-config': video.configure(message); break;
      case 'video-frame': video.pushFrame(message); break;
      default: break;
    }
  },
  onServer(message) { lastHeard = performance.now(); server(message); },
  onBytes(count) { reportBytes += count; hudBytes += count; lastHeard = performance.now(); },
  onState(value) {
    // first=1: how long somebody looked at this page before the box was there at all, which only the page knows; kept=1:
    // the browser opened it from what it had kept (keep.ts), so it works in this car.
    if (value === 'open' && (closedAt || !everOpen)) {
      lifeEvent(11, { downMs: Math.round(performance.now() - (everOpen ? closedAt : 0)), failures: connection.failures,
        ...(everOpen ? {} : { first: 1, kept: navigator.serviceWorker?.controller ? 1 : 0 }) });
      closedAt = 0; everOpen = true;
    }
    if (value === 'closed') { if (!closedAt) { closedAt = performance.now(); linkDownAt = closedAt; } if (!wokeAt) wokeAt = closedAt; reset(painted || holding); state = 'reconnecting'; }
    else if (value === 'connecting') { if (state !== 'reconnecting') state = 'connecting'; }
    else { state = 'waiting'; farewell = null; lastHeard = performance.now(); void loadDisplay(); void checkPage(); }
    render();
  },
  // Reset since this page was kept, or since it was opened: the box's new token, and the page begins again with it.
  onRefused() { void askAccess(5000).then(access => { if (access && access.token !== token) location.reload(); }); },
});
/** Somebody looks at this page and there is no CarPlay on it: the box calls the added iPhones in turn for a while
 *  (CallRound.kt, 2026-12-27). Asked when the page opens, comes back or is tapped, never by a page that just stands
 *  there: an iPhone gone into the house is not to be called back into a car nobody sits in. */
function invite(tapped = false) {
  if (active || document.hidden || !note) return;
  if (!waitingSince) waitingSince = performance.now();
  connection.send(tapped ? { type: 'invite', tapped } : { type: 'invite' });
}
/** Since when somebody has waited for CarPlay here, for the box's log, which never said how long: ev 18 when it came,
 *  ev 19 when they left without it. why: what the box had to say last, by its place in WAITED_FOR, 0 for nothing; the
 *  log takes numbers only. */
let waitingSince = 0;
const WAITED_FOR = ['', 'absent', 'refused', 'wifi', 'unpaired', 'identity', 'identity-unusable', 'bluetooth', 'bluetooth-failed', 'ended'];
function waitOver(ev: 18 | 19) {
  if (!waitingSince) return;
  lifeEvent(ev, { waitMs: Math.round(performance.now() - waitingSince), phones: note?.phones ?? -1,
    why: Math.max(0, WAITED_FOR.indexOf(note?.lacks ?? (note?.ended ? 'ended' : note?.why ?? ''))) });
  waitingSince = 0;
}
el('btn-call').onclick = () => {
  invite(true);
  // The row answers the finger at once; the box says who is being called within its next look.
  note = { ...note, step: 'calling', why: undefined, ended: undefined }; showScreen();
};
/** Heard from the box: what it knows now. Heat is said over CarPlay too, where the stutter is seen; it was on the box's
 *  own page alone. Once in ten minutes at the most: the kernel lets go and takes hold again. */
let hotSaidAt = -Infinity;
function heard(from: BoxNote | undefined) {
  note = from ?? null;
  if (note?.hot && performance.now() - hotSaidAt > 600_000) { hotSaidAt = performance.now(); toast(t('hot')); }
}
/** After this browser's first CarPlay picture, once: where the settings are. Nothing else on the page leads there. */
function firstLook() {
  if (readFlag('f50-tip-panel') || /iPhone|iPod/.test(navigator.userAgent)) return;
  window.setTimeout(() => { if (painted && !panel.open && !readFlag('f50-tip-panel')) { saveFlag('f50-tip-panel', '1'); toast(t('tipPanel')); } }, 4000);
}
const input = new InputController(canvas, send); input.attach();
/** Sends CarPlay day/night only on change; a new session (sentNight reset) always gets the current value. */
function syncNight() {
  if (!active) return;
  const night = nightNow();
  if (night === sentNight) return;
  sentNight = night; send({ type:'night', night });
}
/** hold: the link dropped after a picture was shown (the car froze the browser, 2026-10-14). The last picture stays
 *  up, veiled and with one persistent notice (#recovering: "link lost, reconnecting, touch paused"), while the link
 *  comes back, instead of the full "connecting" screen; the notice goes with a cross-fade on the first new frame. Only
 *  time the page is awake counts towards HOLD_MS (the one-second tick adds it): a wall-clock timer ran on while a
 *  Tesla had the page frozen and cleared the picture the moment it came back, just before the new one arrived. */
const HOLD_MS = 8000;
/** A renegotiation for a new display (2026-10-21): the iPhone comes back in 5-6 s on Wi-Fi, ~10 s on the cable; the
 *  last picture stays up with a notice instead of the black "waiting for iPhone" screen. */
const DISPLAY_HOLD_MS = 20000;
let holding = false, holdAwakeMs = 0, holdForDisplay = false, shownOnce = false;
function reset(hold = false, forDisplay = false) {
  sentNight = null; lag.reset();
  active = painted = false; input.reset(); canvas.inert = true;
  video.close();
  // Every failed try for a new link comes through here again and must not start the count afresh: while the box stayed
  // away the picture was held for good, and the screen that says what to check never came (1.4.1 to 1.8.2).
  if (!hold || !holding || holdForDisplay !== forDisplay) holdAwakeMs = 0;
  holding = hold; holdForDisplay = forDisplay;
  if (hold) showRecovering(t(forDisplay ? 'adjusting' : 'recoveringNotice'));
  else { clearPicture(); hideRecovering(); }
}
function clearPicture() { canvas.getContext('2d')?.clearRect(0,0,canvas.width,canvas.height); }
/** The veil and notice over a held picture (recovering, V1): shown at once, faded out over 250 ms. */
const recovering = el('recovering');
let recoverFade = 0;
function showRecovering(text: string) {
  window.clearTimeout(recoverFade);
  el('recovering-text').textContent = text; recovering.hidden = false;
  requestAnimationFrame(() => { if (!recovering.hidden) recovering.classList.add('on'); });
}
function hideRecovering() {
  if (recovering.hidden) return;
  recovering.classList.remove('on');
  window.clearTimeout(recoverFade); recoverFade = window.setTimeout(() => { recovering.hidden = true; }, 300);
}
function server(message: ServerMessage) {
  if (message.type === 'pong') { lag.pong(performance.now()); return; }
  // Straight back, also before CarPlay starts: the box pauses the picture while this page lags behind.
  if (message.type === 'mark') { connection.send({ type: 'ack', mark: message.mark ?? 0 }); return; }
  // "duck" (the iPhone lowering music under a prompt): nothing to lower on a silent page; a pre-1.3.0 box may still send it.
  if (message.type === 'duck') return;
  if (message.type === 'host-ui' && active) {
    openPanel(); return;
  }
  if (message.type === 'box') { heard(message.box); render(); return; }
  if (message.type === 'bye') { farewell = { why: message.box?.update === 'installing' ? 'update' : 'restart', at: performance.now() }; return; }
  if (message.type !== 'session' && message.type !== 'hello') return;
  if (message.type === 'hello') { heard(message.box); if (!message.sessionActive) invite(); }
  if (!message.sessionActive) {
    // Ended to apply a new display (by this page or another): the phone comes straight back, keep the picture.
    const forDisplay = message.restarting === true || expectRestart;
    endExpectRestart(); reset(forDisplay && (painted || holding), forDisplay); state = forDisplay ? 'renegotiating' : 'waiting';
  }
  else {
    waitOver(18);
    endExpectRestart(); void loadDisplay(); active = true; canvas.inert = false; state = 'starting'; syncNight();
  }
  render();
}
/** The car's on-screen keyboard (1.3.0): a Tesla sometimes raised its keyboard when the browser was brought back to
 *  this page. The keyboard follows the browser's focused element, so nothing in the live view may hold focus: the
 *  canvas lost its tabindex and the focus() on every tap (input.ts; the keys are read on window anyway), and whatever
 *  the browser restores focus to when the page is shown again is blurred, unless a dialog of this page is open (the
 *  settings panel and the option sheet manage their own focus). A keyboard that still appears must not resize the
 *  page: a smaller window would renegotiate CarPlay (the meta viewport's interactive-widget=overlays-content, and
 *  the VirtualKeyboard API where the browser has it). */
function dropStrayFocus() {
  if (document.querySelector('dialog[open]')) return;
  const focused = document.activeElement;
  if (focused instanceof HTMLElement && focused !== document.body) focused.blur();
}
for (const event of ['pageshow', 'focus']) window.addEventListener(event, dropStrayFocus);
document.addEventListener('visibilitychange', () => { if (!document.hidden) dropStrayFocus(); });
{
  const keyboard = (navigator as unknown as { virtualKeyboard?: { overlaysContent: boolean } }).virtualKeyboard;
  if (keyboard) try { keyboard.overlaysContent = true; } catch { /* Then the meta viewport alone decides. */ }
}
/** The panel at one setting's row (1.6.0): the way an error leads to what fixes it. A row inside a folded group
 *  (画质与兼容) unfolds it first; the row is scrolled into view and focused. */
function openSetting(page: string, select: string) {
  openPanel();
  panel.querySelector<HTMLButtonElement>(`[data-settings-page="${page}"]`)?.click();
  const row = panel.querySelector<HTMLElement>(`[data-picker="${select}"]`);
  const fold = row?.closest('details'); if (fold) fold.open = true;
  row?.scrollIntoView({ block: 'center' }); row?.focus();
}
function openPanel() {
  saveFlag('f50-tip-panel', '1');   // found by itself: nothing to say (firstLook)
  if (!panel.open) {
    el('settings-notices').append(el('toast'));
    panel.classList.remove('closing'); panel.showModal();
  }
  void loadDisplay(false);
  scrollEdge();
}
/** The title bar's line only while the page is scrolled under it (2026-12-13, style.css dialog.at-top). */
const settingsBody = panel.querySelector<HTMLElement>('.settings-body')!;
function scrollEdge() { panel.classList.toggle('at-top', settingsBody.scrollTop <= 0); }
settingsBody.addEventListener('scroll', scrollEdge, { passive: true });
/** Leave along the path it came in (downwards since 2026-12-13, a modal view; to the right before), unless motion is
 *  reduced. */
function closePanel() {
  if (!panel.open || panel.classList.contains('closing')) return;
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) { panel.close(); return; }
  panel.classList.add('closing');
  window.setTimeout(() => { panel.classList.remove('closing'); panel.close(); }, 200);
}
// Page navigation changes only host controls; it never changes the video viewport or display settings.
const settingsPages = panel.querySelectorAll<HTMLElement>('[data-settings-content]');
panel.querySelectorAll<HTMLButtonElement>('[data-settings-page]').forEach(button => {
  button.onclick = () => {
    for (const page of settingsPages) page.hidden = page.dataset.settingsContent !== button.dataset.settingsPage;
    panel.querySelectorAll<HTMLButtonElement>('[data-settings-page]').forEach(item => {
      item.setAttribute('aria-current', item === button ? 'page' : 'false');
    });
    settingsBody.scrollTop = 0; scrollEdge();
  };
});
// No access to the box (no token): the hint asks for a reload, and the row under it does it (2026-12-13).
el('btn-reload').onclick = () => location.reload();
el('btn-settings').onclick = openPanel;
el('btn-close').onclick = closePanel;
// Native modal dialogs are in the top layer: keep notices with the controls that triggered them.
panel.addEventListener('close', () => {
  el('app').append(el('toast'));
});
panel.addEventListener('cancel', event => { event.preventDefault(); closePanel(); });
el<HTMLSelectElement>('language').onchange = event => { setLanguage((event.target as HTMLSelectElement).value); render(); };
panel.addEventListener('click', event => { if (event.target !== panel) return; const r=panel.getBoundingClientRect(); if(event.clientX<r.left || event.clientX>r.right) closePanel(); });
/** The box's display as it is now: another page may have changed it (it sent back that page's fps, 2026-10-16). */
async function fetchDisplay(): Promise<Display | null> {
  try { const { ok, body } = await askBox<Display>('/api/display', { cache: 'no-store' }, READ_MS); return ok ? body : null; }
  catch { return null; }
}
/** keep: a read in the background (a new connection) leaves a pick not applied yet as it is (showDisplay); opening
 *  the panel starts from the box's values. */
async function loadDisplay(keep = true) {
  if (displayBusy || !token) return;
  // 「正在读取…」 only for a read that takes a while (1.7.0): from the box on the car's Wi-Fi one takes tens of ms, and the
  // line came and went at every opening of the panel and every reconnection, moving the group under it twice.
  const slow = window.setTimeout(() => { if (!el('display-status').textContent) setDisplayStatus('loading'); }, 500);
  const loaded = await fetchDisplay();
  window.clearTimeout(slow);
  if (!loaded) { setDisplayStatus('loadFail'); return; }
  display = loaded; showDisplay(keep); showLocation(loaded); fit(); scheduleAuto();
}
/** The group's footer says what lasts until something changes - reading, applying, a change waiting for the next
 *  session, a failed read - and goes when that changes, never on a timer (1.7.0: "Saved, reconnecting" spoke for 6 s
 *  and went, and the rows under it moved up by themselves; it is a passing capsule now). */
function setDisplayStatus(key: Key | null) {
  const status = el('display-status');
  if (!key) { delete status.dataset.i18n; status.textContent = ''; return; }   // quiet (what went wrong is a capsule)
  status.dataset.i18n = key; status.textContent = t(key);
}
/** The rows show the box's values; the status line under the button speaks only while something is happening (or a
 *  change waits for the next session). The resolution, codec and frame rate in use are on the debug overlay and under
 *  Connection (1.3.0; the permanent "1920 × 998 / 30 fps / H.265" line said the same thing a third time). */
function showDisplay(keep = true) {
  if (!display) return;
  // A frame rate or UI size picked and not applied yet stays (1.7.0). The automatic fit reads the box 1.5 s after
  // every opening of the panel (adapt) and set the rows back: the pick was undone and the 「应用」 row went, by itself.
  if (!keep || el('apply').hidden) {
    el<HTMLSelectElement>('fps').value = String(display.fps); el<HTMLSelectElement>('ui-scale').value = String(display.uiScale);
  }
  refreshPickers(); applyContentScale(); aimBoxLinks();
  if (display.pending) setDisplayStatus('nextSession');
  else { delete el('display-status').dataset.i18n; el('display-status').textContent = ''; }
  syncApply();
}
/** The apply row (1.4.0) is there only while the picked content size or frame rate differs from the box's, as an iOS
 *  "Set" appears with a change: "Apply and reconnect" while CarPlay runs, "Apply" when there is nothing to cut. */
function syncApply() {
  const row = el<HTMLButtonElement>('apply'), text = el('apply-text');
  const changed = display !== null && (Number(el<HTMLSelectElement>('fps').value) !== display.fps
    || Number(el<HTMLSelectElement>('ui-scale').value) !== display.uiScale);
  row.hidden = !changed;   // while a save is out the row stays, disabled (saveDisplay), until the box answers
  const key: Key = row.classList.contains('busy') ? 'applying' : active ? 'apply' : 'applyNow';
  text.dataset.i18n = key; text.textContent = t(key);
}
/** A change applied from the row says so in the row, with the activity indicator (2026-12-13, HIG Buttons: "Checkout"
 *  becomes "Checking out…" beside the indicator); 「正在应用…」 was a line under the group, which moved the rows below. */
function applyBusy(on: boolean) { el('apply').classList.toggle('busy', on); syncApply(); }
for (const id of ['fps', 'ui-scale']) el<HTMLSelectElement>(id).addEventListener('change', syncApply);
function endExpectRestart() { expectRestart = false; window.clearTimeout(expectTimer); }
/** defer: a sharper picture or another codec for shapes the phone already has; the box keeps it for the next session. */
async function saveDisplay(target: Display, how: { defer?: boolean; reason: string }): Promise<boolean> {
  if (displayBusy || !token) return false;
  displayBusy = true; el<HTMLButtonElement>('apply').disabled = true; el<HTMLFieldSetElement>('display-fields').disabled = true;
  el<HTMLSelectElement>('codec').disabled = true;
  if (how.reason === 'manual') applyBusy(true); else setDisplayStatus('applying');   // the page's own changes keep the footer
  // A renegotiation is coming: hold the layout from now, the session's end may arrive before this answer.
  const restart = active && !how.defer && (!display || !sameStream(display, target));
  if (restart) { expectRestart = true; window.clearTimeout(expectTimer); expectTimer = window.setTimeout(() => { endExpectRestart(); fit(); }, DISPLAY_HOLD_MS); }
  try {
    const { ok, body } = await askBox<{ ok?: boolean; deferred?: boolean; left?: boolean }>(`/api/display?token=${encodeURIComponent(token)}`,
      { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ ...target, defer: how.defer === true, reason: how.reason, page: PAGE_ID }) },
      WRITE_MS);
    if (!ok || !body?.ok) throw new Error();
    if (body.left) {
      // The picture belongs to the car's page (WebHub.watchedElsewhere): this one shows it as it is, and asks again now
      // and then in case it is the only one by then.
      if (restart) { endExpectRestart(); fit(); }
      setDisplayStatus(null);
      window.clearTimeout(leftTimer); leftTimer = window.setTimeout(() => { lastAutoTarget = ''; scheduleAuto(); }, 20_000);
      return true;
    }
    if (body.deferred) { if (display) display.pending = true; setDisplayStatus('deferred'); return true; }
    // A change made here is confirmed by a passing capsule; one the page made by itself says nothing more (its cause
    // has its own capsule: 30 fps, H.264) - the footer said "Saved, reconnecting" for both until 1.7.0.
    display = { ...target, pending: false }; setDisplayStatus(null); if (how.reason === 'manual') toast(t('applied')); return true;
  } catch {
    if (restart) { endExpectRestart(); fit(); }
    // A change made by hand that did not take is a capsule (1.6.2; an alert in 1.6.0-1.6.1, a line in the group's
    // footer before); one the page made by itself keeps its own capsule (the caller's) and says it in the footer.
    if (how.reason === 'manual') { setDisplayStatus(null); toast(t('applyFail')); } else setDisplayStatus('applyFail');
    return false;
  }
  finally { displayBusy=false; el('apply').classList.remove('busy'); el<HTMLButtonElement>('apply').disabled=false; el<HTMLFieldSetElement>('display-fields').disabled=false;
    el<HTMLSelectElement>('codec').disabled = false;
    render(); }
}
function scheduleAuto() {
  window.clearTimeout(autoTimer);
  if (!display || displayBusy || document.hidden || typeof VideoDecoder === 'undefined') return;
  autoTimer=window.setTimeout(() => { void adapt(); },1500);
}
async function adapt() {
  // Not for a hidden page (a covered page reports a small window): a timer set just before the car covered the page
  // fired anyway and renegotiated to 800x400 (Chrome, 2026-10-12).
  const busy = () => !display || displayBusy || document.hidden;
  if (busy()) return;
  // From the box's own, not what this page last saw: fps and size set by another page are kept, not sent back.
  const current = await fetchDisplay();
  if (current && !expectRestart && !holding) { display = current; showDisplay(); showLocation(current); }
  if (busy() || !display) return;
  const urgent = urgentChange; urgentChange = '';
  const target=autoTarget();
  const next={...display,width:target.width,height:target.height,areas:[],area:0,hevc:wantHevc(),realWidthMm:windowMm()};
  const key=`${next.width}x${next.height}${next.hevc?'-h265':''}-${next.realWidthMm}mm`;
  if (key===lastAutoTarget) return;
  // Avoid a reconnect loop even when another viewer has a different screen shape.
  lastAutoTarget=key;
  if (sameStream(display,next)) return;
  // Every window size (and a codec this browser proved it can or cannot handle) renegotiates now: each size is its
  // own CarPlay session at its sharpest resolution (2026-10-23).
  if (!(await saveDisplay(next, { reason: urgent || 'shape' }))) { if (urgent !== 'manual') toast(t('autoFail')); return; }
  fit();
}
/** The window's own size, at the sharpest the box offers: the CSS size times the pixels used (the device pixel ratio
 *  with a fast decoder), width 720 to 1920. With every device pixel used it is the window's size in device pixels,
 *  rounded up to even (2026-12-15: 1184 x 920 in a Tesla, shown without resampling; fit). Each window size is its own
 *  CarPlay session (2026-10-23: one stream shared by several window shapes made small windows soft and cramped). */
function autoTarget() {
  const dpr=window.devicePixelRatio||1, pixels=fastDecoder()?Math.min(2,Math.max(1,dpr)):1, max=1920;
  const exact=pixels===dpr && deviceBox ? exactResolution(deviceBox,max) : null;
  return exact ?? windowResolution(screen.clientWidth*pixels,screen.clientHeight*pixels,max);
}
el<HTMLSelectElement>('codec').value = readFlag('f50-codec') || 'auto';
el<HTMLSelectElement>('codec').onchange=() => { unstay(); saveFlag('f50-codec', el<HTMLSelectElement>('codec').value); lastAutoTarget=''; urgentChange='manual'; scheduleAuto(); };
el<HTMLFormElement>('display-form').onsubmit=event => {
  event.preventDefault();
  // The size is always the window's own (autoTarget; the typed width/height of the custom mode are gone): the form
  // changes frame rate, UI size or codec; the areas are empty now that each window size is its own stream (2026-10-23).
  const size:Pick<Display,'width'|'height'|'areas'|'area'>=display?{width:display.width,height:display.height,areas:[],area:0}:{...autoTarget(),areas:[],area:0};
  void saveDisplay({...size,fps:Number(el<HTMLSelectElement>('fps').value),uiScale:Number(el<HTMLSelectElement>('ui-scale').value),hevc:wantHevc(),realWidthMm:windowMm()},{reason:'manual'});
};
// The window's size in device pixels (2026-12-15): what the browser lays out, which a CSS size times the pixel ratio
// is not (773 CSS px at 1.53 is 1182.7, laid out as 1183). A browser without it keeps the scaled picture.
const resized = new ResizeObserver(entries => {
  const box = entries[0]?.devicePixelContentBoxSize?.[0];
  deviceBox = box && box.inlineSize > 0 && box.blockSize > 0 ? { width: box.inlineSize, height: box.blockSize } : null;
  fit(); scheduleAuto();
});
try { resized.observe(screen, { box: 'device-pixel-content-box' }); } catch { resized.observe(screen); }
// A finger left down when the page goes away or is frozen stays down on the phone: lift every contact first.
window.addEventListener('pagehide', () => input.releaseAll());
document.addEventListener('visibilitychange',()=>{
  pageEvent(document.hidden ? 1 : 2);
  if (document.hidden) { input.releaseAll(); waitOver(19); return; }
  // The picture at once instead of the phone's next keyframe; without CarPlay, the iPhones are called.
  send({ type:'keyframe' }); fit(); scheduleAuto(); invite();
});
/** Straight into the viewer log, not only every 10 s: ev 1 hidden, 2 shown, 5 resized (3/4, DOM fullscreen, are gone). */
function pageEvent(ev: number) {
  connection.send({type:'stats',stats:{ev,hidden:document.hidden?1:0,width:screen.clientWidth,height:screen.clientHeight,...viewport()}});
}
/** Which page build runs (raised with each build tried in the car). */
const BUILD = 202701021400;
/** What the browser says of the space it gives the page, to find the car's bar over a fullscreen page (2026-10-13):
 *  window, visual viewport (and its offset), screen, available screen, outer window, pixel ratio. */
function viewport(): Record<string, number> {
  const v = window.visualViewport, d = window.screen;
  return { build:BUILD, iw:window.innerWidth, ih:window.innerHeight, vw:Math.round(v?.width ?? -1), vh:Math.round(v?.height ?? -1),
    vt:Math.round(v?.offsetTop ?? -1), sw:d.width, sh:d.height, sah:d.availHeight, oh:window.outerHeight,
    dpr:Math.round(window.devicePixelRatio*100), dprK:Math.round(window.devicePixelRatio*1000), ...boxStats() };
}
/** The window in device pixels as the browser lays it out, and whether the picture is shown pixel for pixel
 *  (2026-12-15): the page's size choice rests on this box, which the reports before only let one infer from a pixel
 *  ratio rounded to two places (1.53 x 773 CSS px is 1183, 1.529 x 773 is 1182). */
function boxStats(): Record<string, number> {
  return { ...(deviceBox ? { boxW: deviceBox.width, boxH: deviceBox.height } : {}), exact: shownExact ? 1 : 0 };
}
// ev 5: the window changed size (debounced), with what the browser says of it.
let resizeTimer = 0;
window.addEventListener('resize', () => { window.clearTimeout(resizeTimer); resizeTimer = window.setTimeout(() => pageEvent(5), 400); });
window.setInterval(()=>{
  const now=performance.now(),fps=frames*1000/Math.max(1,now-lastStats);frames=0;lastStats=now;
  // Plain punctuation between the facts (1.6.0: middle dots read as machine-made).
  const sep = language === 'zh' ? '，' : ', ';
  el('stats').textContent=painted?`${canvas.width} × ${canvas.height}${sep}${fps.toFixed(0)} fps${sep}${display?.hevc ? 'H.265' : 'H.264'}`:t('none');
  el('latency').textContent=painted?`${video.decodeLatencyMs.toFixed(0)} ms`:t('none');
},750);
// Which browser the car runs.
const chromeMajor=Number(/Chrome\/(\d+)/.exec(navigator.userAgent)?.[1] ?? 0),webView=/; wv\)/.test(navigator.userAgent)?1:0;
// Once a second while CarPlay runs: the pong comes back behind every frame still queued for this page.
window.setInterval(()=>{ if (active) { lag.sent(performance.now()); connection.send({type:'ping'}); } },1000);
/** Coming back after the car froze the browser (a Tesla away from it: reverse gear, another app; 2026-10-14). The
 *  iPhone's CarPlay never stopped; only this page's link to the box may have. On a sign of coming back (a one-second
 *  tick over 2.5 s late, the page shown again, "resume", the network back) the page asks on its link first: the box
 *  keeps a silent page's link for 10 minutes with its sound held back, and an answer within PROBE_MS means a
 *  keyframe and the picture go on over it (21 ms to the first picture in the car). Without an answer a new link
 *  replaces it (the box drops the old one by this page's id). A reload, which loses the sound's unlock, only as the
 *  last resort: no link for RELOAD_AFTER_MS while the box answers. The last picture stays up meanwhile (reset, hold).
 *  A Tesla also leaves its Wi-Fi out of Park unless "Remain connected in Drive" is on: then the link comes back on
 *  "online". Viewer log: ev 8 frozen (gapMs), 11 link open again (downMs), 12 reloading (newer=1: for a page the box
 *  has replaced, checkPage), 13 back (how: 1 same link,
 *  2 new link, 3 network back), 14 first picture (pictureMs since waking), 17 decoder (see decoderError), 18 CarPlay
 *  after a wait and 19 left without it (waitOver). */
const PROBE_MS = 600, RELOAD_AFTER_MS = 15000;
let lastTick = performance.now(), lastHeard = performance.now(), revived = 0, hiddenMeanwhile = document.hidden;
let askedAccessAt = 0, reloading = false, closedAt = 0, everOpen = false, lifecycle: Record<string, number> = {}, probing = 0, wokeAt = 0;
/** Straight into the viewer log whenever the link is open (also before CarPlay runs), else with the next open. */
function lifeEvent(ev: number, data: Record<string, number> = {}) {
  lifecycle = { ...lifecycle, ev, ...data };
  if (connection.send({ type:'stats', stats: lifecycle })) lifecycle = {};
}
function revive() { revived++; lastHeard = performance.now(); connection.restart(); }
function wake(why: number) {
  if (!token || probing || reloading) return;
  const asked = performance.now();
  if (asked - lastHeard < 1500) return;   // the box was heard just now: nothing was frozen
  wokeAt = asked;
  if (!connection.isOpen) { revive(); lifeEvent(13, { how: 2, why }); return; }   // no link to ask on
  probing = window.setTimeout(() => {
    probing = 0;
    if (lastHeard > asked) { lifeEvent(13, { how: 1, why, ms: Math.round(lastHeard - asked) }); send({ type:'keyframe' }); invite(); return; }
    revive();
    lifeEvent(13, { how: 2, why });
  }, PROBE_MS);
  connection.send({ type:'ping' });
  connection.send({ type:'keyframe' });
}
/** A box upgraded under an open page (1.6.7, fresh.ts): whenever the link opens, the page reads index.html again and
 *  reloads once when the box no longer serves the page this tab runs. The car keeps a tab for days: on 2026-11-15 it
 *  still ran a page from 1.4.x or earlier against a 1.6.5 box. CarPlay goes on meanwhile (the new page asks for the
 *  same picture, about half a second). With the panel open the reload waits until it is closed. Viewer log: ev 12
 *  with newer=1. */
const pageWatch = new PageWatch((window as unknown as { playportEntry?: string }).playportEntry ?? '');
const RELOADED_FOR = 'f50-reloaded-for';
async function checkPage() {
  let served: string | null = null;
  try {
    const response = await fetch('./index.html', { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    if (response.ok) served = await response.text();
  } catch { /* the box did not answer: the next opening asks again */ }
  if (!served || !pageWatch.changed(served) || reloading) return;
  const mark = pageMark(served);
  try {
    if (sessionStorage.getItem(RELOADED_FOR) === mark) return;   // reloaded for this page already and still not it
    sessionStorage.setItem(RELOADED_FOR, mark);
  } catch { return; }   // without the note a page that stays different would reload for ever
  const go = () => { reloading = true; lifeEvent(12, { newer: 1 }); location.reload(); };
  if (panel.open) panel.addEventListener('close', go, { once: true }); else go();
}
/** The last resort: a reload, as a refresh by hand always came back, while the box answers (a reload while the box
 *  restarts would leave the browser's own error page). */
function reloadWhenBoxAnswers() {
  if (reloading) return;
  reloading = true;
  lifeEvent(12);
  // Not when the link came back while the answer was on its way: CarPlay is on the screen again then.
  void fetch('./receiver-access.json', { cache: 'no-store', signal: AbortSignal.timeout(5000) })
    .then(r => { if (r.ok && !connection.isOpen) location.reload(); else reloading = false; })
    .catch(() => { reloading = false; });
}
// A hidden page's timers are slowed on purpose (the XPeng's reverse camera hides the page, and its link lives on):
// lateness then is no freeze.
document.addEventListener('visibilitychange', () => { if (document.hidden) hiddenMeanwhile = true; else wake(4); });
document.addEventListener('resume', () => wake(6));
window.addEventListener('online', () => { if (token && !connection.isOpen) { lifeEvent(13, { how: 3 }); revive(); } });
window.setInterval(() => {
  const now = performance.now(), gap = now - lastTick, late = gap > 2500 && !hiddenMeanwhile;
  lastTick = now; hiddenMeanwhile = document.hidden;
  // A gap in the picture while this timer did not run is the browser stopping the page, not a freeze (1.8.2).
  video.pageTick(now, late ? gap : 0);
  // Opened before the box answered, in a browser that has never had its token: it is asked for until it is there.
  if (!token) { if (!document.hidden && now - askedAccessAt > 3000) { askedAccessAt = now; void askAccess(2800).then(access => { if (access) location.reload(); }); } return; }
  if (holding && !late) { holdAwakeMs += Math.min(gap, 1000); if (holdAwakeMs > (holdForDisplay ? DISPLAY_HOLD_MS : HOLD_MS)) { holding = false; hideRecovering(); clearPicture(); fit(); render(); } }
  // The car slept meanwhile and the box with it: both start now, whatever the clock says.
  if (late && !connection.isOpen) { linkDownAt = now; farewell = null; }
  if (!painted && (state === 'connecting' || state === 'reconnecting')) showScreen();   // the elapsed time
  if (late) { lifeEvent(8, { gapMs: Math.round(gap) }); wake(1); }
  // The link died while in view: the box says something five times a second on every link (its marks), CarPlay or not.
  // Until 1.8.2 only a page showing CarPlay looked, and one waiting for the iPhone while the box lost its power stayed
  // at 「等待 iPhone」 until the browser's own check of the connection, 45 s and more, with CarPlay long back on the box.
  else if (connection.isOpen && !document.hidden && now - lastHeard > 8000) revive();
  else if (!document.hidden && closedAt && now - closedAt > RELOAD_AFTER_MS) reloadWhenBoxAnswers();
}, 1000);
// What the report says of touches (review 2027-01-02): "taps" is every finger put down, "touches" those that could be
// timed and "touchMs", "touchMaxMs" their delay to the next picture. Only a touch on a still screen can be timed, since
// on a moving one the next picture would have come anyway; until 1.8.5 the report had the timed ones alone (5 to 7 a
// drive), and how many there had been in all was not known. "dark": the browser says the car's screen is dark
// (prefers-color-scheme), "night": what this page asks CarPlay for; whether the first follows the car is what a drive
// into the evening will show (then 「跟随系统」 can do what 「日落到日出」 works out). The start-up times, which never
// change while the page stays, come with every sixth report (and with the first picture, ev 16).
window.setInterval(()=>{
  const now=performance.now(),seconds=Math.max(1,(now-reportStart)/1000),stalls=video.takeStalls(),taps=input.takeDowns();
  send({type:'stats',stats:{fps:reportFrames/seconds,decodeMs:video.decodeLatencyMs,queue:video.decodeQueueSize,
    kbps:reportBytes*8/1000/seconds,hidden:document.hidden?1:0,
    width:canvas.width,height:canvas.height,...boxStats(),...(taps?{taps}:{}),...(touchCount?{touchMs:touchSum/touchCount,touchMaxMs:touchMax,touches:touchCount}:{}),
    dark:darkQuery.matches?1:0,night:nightNow()?1:0,
    ...(reports++%6===0?startupStats():{}),chrome:chromeMajor,compat:compatDisplay?1:0,desync:video.desynchronized,build:BUILD,webView,teslaMode:TESLA?1:0,...(revived?{revived}:{}),fastDecoder:fastDecoder()?1:0,hevcDecodes:hevcDecodes?1:0,hevc:display?.hevc?1:0,...stalls,...lag.take(performance.now()),...locationFeed.take(),...sunStats(),...(locationFeed.enabled?{locGcj:datumInUse()==='gcj02'?1:0,locAuto:datumSelect.value==='auto'?1:0}:{})}});
  judgeDecoder(video.decodeLatencyMs, reportFrames/seconds);
  if (active) judgeFrameRate(stalls.caughtUp);
  reportFrames=0;reportBytes=0;reportStart=now;touchSum=0;touchCount=0;touchMax=0;
},10000);
// Debug overlay: off unless turned on in Display (kept in this browser); nothing is counted differently while it is off.
const hud = el('debug-hud'), hudSwitch = el<HTMLInputElement>('debug-hud-on');
hudSwitch.checked = readFlag('f50-debug-hud') === '1';
hudSwitch.onchange = () => { saveFlag('f50-debug-hud', hudSwitch.checked ? '1' : '0'); hud.hidden = !hudSwitch.checked; updateHud(); };
hud.hidden = !hudSwitch.checked;
const compatSwitch = el<HTMLInputElement>('compat-display-on');
compatSwitch.checked = compatDisplay;
compatSwitch.onchange = () => { saveFlag('f50-compat-display', compatSwitch.checked ? '1' : '0'); location.reload(); };
// Car location (1.4.0, docs/LOCATION.md): the switch and datum live on the box (the iPhone learns of the location
// source when it identifies the accessory); the browser's permission is this page's. Off until switched on here.
const locationSwitch = el<HTMLInputElement>('car-location-on'), datumSelect = el<HTMLSelectElement>('car-location-datum');
const datumRow = el<HTMLButtonElement>('car-location-datum-row');
let lastFix: Fix | null = null, hudFixes = 0, locationBusy = false;
/** The car browser's time zone goes with each fix: the box's "auto" datum tells mainland China by it (1.5.0). */
const zone = browserZone();
const DATUM_NAME: Record<string, string> = { wgs84: 'WGS-84', gcj02: 'GCJ-02' };
/** The datum the box applies to the last fix: the chosen one, or what "auto" comes to here. */
function datumInUse(): string {
  return datumSelect.value !== 'auto' ? datumSelect.value : lastFix ? autoDatum(lastFix.lat, lastFix.lon, zone) : 'wgs84';
}
const locationFeed = new LocationFeed(fix => {
  lastFix = fix; hudFixes++; showDatumChoices(); rememberPlace(fix.lat, fix.lon);
  send({ type: 'location', location: zone ? { ...fix, zone } : fix });
}, navigator.geolocation, () => !document.hidden, () => toast(t('locationDenied')));
/** The datum row shows inside China's rectangle only (or once GCJ-02 is chosen). Each choice carries the position it
 *  would give the iPhone, written as the iPhone's Compass app writes it: the one that matches Compass is right.
 *  "Automatic" also says which of the two it comes to here. */
function showDatumChoices() {
  const china = lastFix !== null && inChina(lastFix.lat, lastFix.lon);
  datumRow.hidden = !locationSwitch.checked || !(china || datumSelect.value === 'gcj02');
  if (!lastFix) return;
  const zh = language === 'zh', [gLat, gLon] = gcjToWgs(lastFix.lat, lastFix.lon);
  const wgs = compassText(lastFix.lat, lastFix.lon, zh), gcj = compassText(gLat, gLon, zh);
  const auto = autoDatum(lastFix.lat, lastFix.lon, zone);
  for (const option of Array.from(datumSelect.options)) {
    option.dataset.detail = option.value === 'auto' ? `${DATUM_NAME[auto]}${language === 'zh' ? '：' : ': '}${auto === 'gcj02' ? gcj : wgs}` : option.value === 'gcj02' ? gcj : wgs;
  }
}
function applyLocation(on: boolean, datum: string) {
  locationSwitch.checked = on; datumSelect.value = datum === 'gcj02' || datum === 'wgs84' ? datum : 'auto';
  locationFeed.setEnabled(on); showDatumChoices(); refreshPickers();
}
function showLocation(from: Display) { if (!locationBusy) applyLocation(from.carLocation === true, from.carLocationDatum ?? 'auto'); }
/** On asks the browser first (its prompt, the first time); a refusal leaves the switch off. On reconnects CarPlay
 *  once, for the iPhone to learn of the new location source; off and a new datum take effect at once. The datum goes
 *  to the box only when the owner picked one (picked): the switch alone leaves the box's as it is. */
async function setLocation(on: boolean, datum: string, picked = false) {
  if (!token || locationBusy) return;
  const was = { on: locationFeed.enabled, datum: datumSelect.value };
  locationBusy = true; locationSwitch.disabled = true;
  try {
    if (on && !was.on) {
      const permission = await askLocation(navigator.geolocation);
      // What the tap could not do is a capsule, as for 「应用」 (1.6.2; an alert in 1.6.1, a line under the group before);
      // the switch goes back.
      if (permission !== 'granted') { applyLocation(false, was.datum); toast(t(permission === 'denied' ? 'locationOnDenied' : 'locationOnUnavailable')); return; }
    }
    const { ok, body } = await askBox<{ ok?: boolean; restarting?: boolean }>(`/api/location?token=${encodeURIComponent(token)}`,
      { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(picked ? { enabled: on, datum } : { enabled: on }) }, WRITE_MS);
    if (!ok || !body?.ok) throw new Error();
    applyLocation(on, datum);
    // A passing capsule, wherever it is tapped (1.7.0): under the 导航 group while the panel was open it spoke for 6 s
    // and went, and the page under it moved by itself.
    if (body.restarting) toast(t('locationReconnecting'));
  } catch { applyLocation(was.on, was.datum); toast(t('locationFail')); }
  finally { locationBusy = false; locationSwitch.disabled = false; }
}
locationSwitch.onchange = () => { void setLocation(locationSwitch.checked, datumSelect.value); };
datumSelect.onchange = () => { void setLocation(true, datumSelect.value, true); };
function updateHud() {
  const now = performance.now(), seconds = Math.max(0.25, (now - hudStart) / 1000);
  if (!hud.hidden) drawHud(hudLines({ width: painted ? canvas.width : 0, height: canvas.height, fps: hudFrames / seconds,
    hevc: display ? display.hevc : null, videoKbps: hudBytes * 8 / 1000 / seconds, decodeMs: video.decodeLatencyMs,
    queue: video.decodeQueueSize, rttMs: lag.last,
    ...(painted && deviceBox ? { shown: { exact: shownExact, boxW: deviceBox.width, boxH: deviceBox.height } } : {}),
    ...(display?.widthMm ? { widthMm: display.widthMm } : {}),
    freezes: video.freezesWithin(60_000, now),
    ...(locationFeed.enabled ? { location: { perSecond: hudFixes / seconds, kmh: lastFix?.speed === undefined ? null : lastFix.speed * 3.6,
      datum: `${DATUM_NAME[datumInUse()]}${datumSelect.value === 'auto' ? (language === 'zh' ? ' 自动' : ' auto') : ''}` } } : {}) },
    language === 'zh'));
  hudFrames = 0; hudBytes = 0; hudStart = now; hudFixes = 0;
}
/** One row a line; a middling figure is yellow, a bad one red, the rest white (debug-hud.ts). */
function drawHud(lines: { text: string; level?: string }[]) {
  hud.textContent = '';
  for (const line of lines) {
    const row = document.createElement('div');
    row.textContent = line.text;
    if (line.level) row.className = line.level;
    hud.append(row);
  }
}
window.setInterval(updateHud, 1000);
render();fit();if(token) connection.connect();
keepPage();
// Back from the box page (1.5.0): a visit that began in the settings panel returns to it, at the category it left
// from, and 完成 then returns to CarPlay - one step at a time, as the way in. The fragment is dropped at once, so a
// reload shows the picture and not the panel.
const backTo = panelFromHash(location.hash);
if (backTo) {
  try { history.replaceState(null, '', location.pathname + location.search); } catch { /* The fragment stays; it only reopens the panel on a reload. */ }
  panel.querySelector<HTMLButtonElement>(`[data-settings-page="${backTo}"]`)?.click();
  openPanel();
}

nightSelect.onchange = () => {
  localStorage.setItem('f50-night-mode', nightSelect.value);
  if (nightSelect.value === 'schedule') placeForSun(true);
  syncNight(); render();
};
if (parseNightMode(nightSelect.value) === 'schedule') placeForSun(false);
darkQuery.addEventListener('change', () => { syncNight(); render(); });
window.setInterval(() => { syncNight(); applyTheme(); if (panel.open) render(); }, 30000);

// Native <select> lists are drawn by the car browser at the OS size; the rows open the page's own option sheet instead.
attachPickers(panel, el<HTMLDialogElement>('picker'));
// A second-level section (details) opened near the bottom of a short window unfolds below the fold: scroll it into
// view, whole when it fits, else from its title (the 773×601 Tesla window shows about five rows).
panel.querySelectorAll<HTMLDetailsElement>('details').forEach(details => {
  details.addEventListener('toggle', () => {
    if (!details.open) return;
    const own = details.getBoundingClientRect(), view = settingsBody.getBoundingClientRect();
    if (own.bottom <= view.bottom) return;
    details.scrollIntoView({ block: own.height > view.height ? 'start' : 'end', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  });
});
// 「兼容性检测」 replaces the panel; its ‹ brings the panel back as it was (the same page, 「连接与兼容性」 still
// open) with this row in view, as a pushed iOS page returns to its list (owner, 2026-11-14: it went back to CarPlay).
const browserCheckRow = el('browser-check-show');
browserCheckRow.onclick = () => {
  panel.close();
  (window as unknown as { F50BrowserCheck: { show(back: () => void): void } }).F50BrowserCheck.show(() => {
    openPanel();
    browserCheckRow.scrollIntoView({ block: 'center' }); browserCheckRow.focus();
  });
};
