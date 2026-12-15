/** Debug overlay over the picture (2026-10-16, asked for in the car): a few numbers only, refreshed once a second
 *  while the switch in Display is on. It takes no touches (pointer-events: none), so CarPlay under it works as usual.
 *
 *  One fact a line, each with its name, and the figures that say how well things go in green, yellow or red
 *  (2026-12-15, after the overlay of another app the owner showed). Two long lines before, their facts joined by middle
 *  dots, which the owner reads as machine-made (ADR-22 point 7; the panel lost its own in 1.6.0). A line of its own
 *  needs nothing to join it to the next, a figure keeps its place while the others change length, and the reader
 *  need not know what is normal. */
export interface HudSample {
  width: number; height: number; fps: number; hevc: boolean | null;
  videoKbps: number; decodeMs: number; queue: number;
  /** Last ping round trip to the box (the pong queues behind every frame not yet sent), -1 before the first. */
  rttMs: number;
  /** How the picture meets the screen (2026-12-15): one stream pixel per device pixel, or scaled to a window of
   *  boxW x boxH device pixels. Absent where the browser does not say. */
  shown?: { exact: boolean; boxW: number; boxH: number };
  /** The width CarPlay was told, in mm (2026-12-15): the window's real width times the content-size setting. */
  widthMm?: number;
  /** Freezes the page counted in the last minute (video.ts): a gap of over 250 ms with frames flowing around it. */
  freezes?: number;
  /** Car location (1.4.0), while its switch is on: fixes sent per second, the last speed (km/h, null unknown) and,
   *  since 1.5.0, the datum the box applies ("GCJ-02 auto"). */
  location?: { perSecond: number; kmh: number | null; datum?: string };
}

function rate(kbps: number) { return kbps >= 1000 ? `${(kbps / 1000).toFixed(1)} Mbps` : `${Math.round(kbps)} kbps`; }

export type Level = 'good' | 'fair' | 'bad';
export interface HudLine { text: string; level?: Level }
/** Where a figure turns yellow (`fair`) and red (`bad`); below `fair` it is green. Limits the program already acts
 *  on, or what a drive showed, not new judgements:
 *  - decode: under 12 ms is the page's "fast decoder", over 40 ms its "slow decoder" (main.ts judgeDecoder);
 *  - queue: a still screen leaves one or two frames in the decoder, at 8 the page skips to a keyframe (video.ts);
 *  - round trip: at 150 ms the box stops calling a page prompt (LagGate, half of its 300 ms); 50 ms is three frames at
 *    60 a second, and on the drive of 2026-12-13 nine in ten ten-second windows had 22 ms or less as their worst;
 *  - freezes in a minute: that drive had one in about two minutes (101 in 3 h 16 min).
 *  A picture shown pixel for pixel is green, a scaled one yellow. The size, the width told, the frame rate and the
 *  bit rate have no good or bad: a still screen brings one frame a second.
 *  The colour goes by the figure as shown (whole milliseconds), so a line never has the colour of another number. */
export const LIMITS = { decodeMs: { fair: 12, bad: 41 }, queue: { fair: 3, bad: 8 }, roundTripMs: { fair: 50, bad: 150 }, freezes: { fair: 1, bad: 3 } };
function level(value: number, limit: { fair: number; bad: number }): Level { return value >= limit.bad ? 'bad' : value >= limit.fair ? 'fair' : 'good'; }

export function hudLines(s: HudSample, zh: boolean): HudLine[] {
  const lines: HudLine[] = [];
  if (s.width) {
    lines.push({ text: `${s.width}×${s.height}${s.hevc === null ? '' : s.hevc ? ' H.265' : ' H.264'}` });
    // 「点对点」: the word a monitor's menu uses for one picture pixel per screen pixel.
    if (s.shown) lines.push(s.shown.exact ? { text: zh ? '点对点' : 'Pixel for pixel', level: 'good' }
      : { text: `${zh ? '缩放到' : 'Scaled to'} ${s.shown.boxW}×${s.shown.boxH}`, level: 'fair' });
    if (s.widthMm) lines.push({ text: `${zh ? '屏宽' : 'Width'} ${s.widthMm} mm` });
    lines.push({ text: `${Math.round(s.fps)} fps` }, { text: rate(s.videoKbps) },
      { text: `${zh ? '解码' : 'Decode'} ${Math.round(s.decodeMs)} ms`, level: level(Math.round(s.decodeMs), LIMITS.decodeMs) },
      { text: `${zh ? '队列' : 'Queue'} ${s.queue}`, level: level(s.queue, LIMITS.queue) });
  } else lines.push({ text: zh ? '尚无画面' : 'No picture yet' });
  lines.push(s.rttMs >= 0 ? { text: `${zh ? '往返' : 'Round trip'} ${Math.round(s.rttMs)} ms`, level: level(Math.round(s.rttMs), LIMITS.roundTripMs) }
    : { text: zh ? '往返 无' : 'Round trip none' });
  if (s.width && s.freezes !== undefined) lines.push({ text: zh ? `一分钟内卡顿 ${s.freezes} 次` : `Freezes in a minute ${s.freezes}`,
    level: level(s.freezes, LIMITS.freezes) });
  if (s.location) {
    lines.push({ text: `${zh ? '车辆定位' : 'Car location'} ${s.location.perSecond.toFixed(1)}/s` });
    if (s.location.kmh !== null) lines.push({ text: `${Math.round(s.location.kmh)} km/h` });
    if (s.location.datum) lines.push({ text: s.location.datum });
  }
  return lines;
}
